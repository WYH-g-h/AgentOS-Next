# extensions/native/system/tokenizer
import os

import tiktoken

from core.definitions.tokenizer import TokenizerProtocol
from extensions.native.system.paths import PathService


class Tokenizer(TokenizerProtocol):
    """统一 token 计数器：优先离线 assets/cl100k_base.tiktoken，回退联网下载。"""

    def __init__(self, paths: PathService | None = None):
        paths = paths or PathService()
        tokenizer_path = paths.tokenizer_file
        if os.path.exists(tokenizer_path):
            from tiktoken.load import load_tiktoken_bpe
            self.encoding = tiktoken.Encoding(
                name="cl100k_base",
                pat_str=r"""'s|'t|'re|'ve|'m|'ll|'d| ?\p{L}+| ?\p{N}+| ?[^\s\p{L}\p{N}]+|\s+(?!\S)|\s+""",
                mergeable_ranks=load_tiktoken_bpe(tokenizer_path),
                special_tokens={"<|endoftext|>": 100257}
            )
        else:
            self.encoding = tiktoken.get_encoding('cl100k_base')

    def count(self, text) -> int:
        if text is None:
            return 0
        if isinstance(text, list):
            text = " ".join(
                str(block.get("text", "")) if isinstance(block, dict) else str(block)
                for block in text
            )
        return len(self.encoding.encode(str(text)))

    def encode(self, text: str) -> list[int]:
        return self.encoding.encode(text)
