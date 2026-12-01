import os
import threading
import time

from langchain_chroma import Chroma
from langchain_ollama import OllamaEmbeddings
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from config import BASE_DIR, DB_DIR,RAG_DB


class MemoryManager:
    def __init__(self):
        self.embeddings = OllamaEmbeddings(model='nomic-embed-text:latest')

        self.user_memory = Chroma(
            embedding_function=self.embeddings,
            collection_name='user_memory',
            persist_directory=DB_DIR
        )

        # 存储本地文档切片知识（对应你之前的 doc_knowledge_base）
        self.doc_memory = Chroma(
            embedding_function=self.embeddings,
            collection_name='doc_knowledge',
            persist_directory=RAG_DB
        )

        # 文档切块器
        self.text_splitter = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=50)
        self.db_lock=threading.Lock()

    def save_user_memory(self, text: str, metadata: dict = None) -> str:
        with self.db_lock:
            # 简单查重
            existing = self.user_memory.similarity_search(text, k=1)
            if existing and existing[0].page_content == text:
                return "已存在"

            doc = Document(page_content=text, metadata=metadata or {})
            self.user_memory.add_documents([doc])
            return "成功"

    def search_user_memory(self, query: str, k: int = 3) -> str:
        with self.db_lock:
            res = self.user_memory.similarity_search(query, k=k)
            return '\n'.join([r.page_content for r in res]) if res else ""


    def update_user_memory(self,doc_id:str,new_text:str):
        with self.db_lock:
            doc=Document(page_content=new_text,id=doc_id)
            self.user_memory.update_document([doc])
            return "更新成功"

    def delete_user_memory(self,doc_id:str):
        with self.db_lock:
            self.user_memory.delete(ids=doc_id)
            return "删除成功"

    def ingest_document(self, filepath: str):
        """读取本地文件并存入 RAG 库"""
        full_path = os.path.join(BASE_DIR, filepath)
        if not os.path.exists(full_path):
            return f"文件不存在: {filepath}"

        with open(full_path, 'r', encoding='utf-8') as f:
            text = f.read()

        chunks = self.text_splitter.split_text(text)
        docs = [Document(page_content=chunk, metadata={"source": filepath}) for chunk in chunks]

        self.doc_memory.add_documents(docs)
        return f"成功将 {filepath} 切分为 {len(chunks)} 个片段并存入知识库。"

    def search_doc_knowledge(self, query: str, k: int = 3) -> str:
        """检索 RAG 库"""
        res = self.doc_memory.similarity_search(query, k=k)
        if not res:
            return "知识库中未找到相关内容。"

        output = []
        for r in res:
            source = r.metadata.get("source", "未知来源")
            output.append(f"【来源: {source}】\n{r.page_content}")
        return "\n\n".join(output)

    def search_user_memory_with_score(self, query: str, k: int = 3):
        return self.user_memory.similarity_search_with_score(query, k=k)


# 全局单例（所有工具共用这一个实例）
memory_mgr = MemoryManager()