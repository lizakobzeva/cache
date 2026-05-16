from src.strategies.cache_aside import CacheAsideStrategy
from src.strategies.write_back import WriteBackStrategy
from src.strategies.write_through import WriteThroughStrategy

STRATEGIES = {
    "cache_aside": CacheAsideStrategy,
    "write_through": WriteThroughStrategy,
    "write_back": WriteBackStrategy,
}
