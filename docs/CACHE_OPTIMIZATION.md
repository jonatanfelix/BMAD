# Cache Strategy Optimization

## Current Implementation Analysis

### ✅ What's Working

1. **Context Isolation (Fixed):**
   - Cache key now includes `context_id` (job_id)
   - Different videos get separate cache entries
   - No cross-video contamination

2. **TTL Expiration:**
   - Default: 24 hours (`timedelta(hours=24)`)
   - Expired entries deleted on access
   - Prevents stale data accumulation

3. **Cache Structure:**
```json
{
  "md5_hash": {
    "response": "...",
    "timestamp": "2026-02-06T23:56:03.021154",
    "context_id": "job_id_here"
  }
}
```

---

## ⚠️ Identified Issues

### Issue 1: **No Proactive Cleanup**
**Problem:** Expired entries only deleted when accessed  
**Impact:** Cache file grows indefinitely with unused entries  
**Example:**
```json
{
  "old_hash_1": {"timestamp": "2026-01-01T10:00:00", "context_id": "old_job"},
  "old_hash_2": {"timestamp": "2026-01-02T10:00:00", "context_id": "another_old_job"},
  ...
  "recent_hash": {"timestamp": "2026-02-06T23:56:03", "context_id": "current_job"}
}
```
After 30 days: 30 jobs × 2 LLM calls = 60 entries (even if expired)

---

### Issue 2: **No Size Limit**
**Problem:** No maximum cache size  
**Impact:** Cache file could grow to MB/GB in production  
**Calculation:**
- Average LLM response: 2KB (JSON with clips)
- 1000 jobs: 1000 × 2 calls × 2KB = 4MB
- 10,000 jobs: 40MB
- 100,000 jobs: 400MB

---

### Issue 3: **No Cache Health Monitoring**
**Problem:** No visibility into cache performance  
**Impact:** Can't detect if cache is helping or just growing

---

## 🛠️ Recommended Fixes

### Fix 1: Proactive Cleanup on Save

**Add to `modules/viral_clip_detector_lightweight.py`:**

```python
def _save_cache(self):
    """Save cache and cleanup expired entries."""
    # Cleanup expired entries before saving
    now = datetime.now()
    expired_keys = [
        key for key, entry in self.cache.items()
        if now - datetime.fromisoformat(entry.get('timestamp', '1970-01-01T00:00:00')) >= self.ttl
    ]
    
    if expired_keys:
        logger.debug(f"🧹 Cleaning up {len(expired_keys)} expired cache entries")
        for key in expired_keys:
            del self.cache[key]
    
    with open(self.cache_file, 'w', encoding='utf-8') as f:
        json.dump(self.cache, f, indent=2)
```

**Impact:**
- Automatically removes expired entries on every write
- Keeps cache file small
- No manual cleanup needed

---

### Fix 2: Size-Based Eviction (LRU)

**Add to `LLMCache` class:**

```python
class LLMCache:
    def __init__(self, cache_file: str = 'cache/llm_responses.json', 
                 ttl_hours: int = 24, 
                 max_entries: int = 1000):  # NEW parameter
        self.cache_file = cache_file
        self.ttl = timedelta(hours=ttl_hours)
        self.max_entries = max_entries
        self.cache = self._load_cache()
    
    def _save_cache(self):
        """Save cache with size limit enforcement."""
        # 1. Cleanup expired entries
        now = datetime.now()
        expired_keys = [
            key for key, entry in self.cache.items()
            if now - datetime.fromisoformat(entry.get('timestamp', '1970-01-01T00:00:00')) >= self.ttl
        ]
        
        for key in expired_keys:
            del self.cache[key]
        
        # 2. Enforce max entries (LRU eviction)
        if len(self.cache) > self.max_entries:
            # Sort by timestamp (oldest first)
            sorted_entries = sorted(
                self.cache.items(),
                key=lambda x: x[1].get('timestamp', '1970-01-01T00:00:00')
            )
            
            # Keep only the newest max_entries
            entries_to_remove = len(self.cache) - self.max_entries
            logger.info(f"🧹 Cache size limit reached: removing {entries_to_remove} oldest entries")
            
            for key, _ in sorted_entries[:entries_to_remove]:
                del self.cache[key]
        
        with open(self.cache_file, 'w', encoding='utf-8') as f:
            json.dump(self.cache, f, indent=2)
```

**Impact:**
- Guarantees cache never exceeds 1000 entries (configurable)
- Automatically evicts oldest entries when limit reached
- Protects against runaway growth

---

### Fix 3: Cache Health Monitoring

**Add new method to `LLMCache`:**

```python
def get_stats(self) -> dict:
    """Get cache statistics for monitoring."""
    if not self.cache:
        return {
            'total_entries': 0,
            'expired_entries': 0,
            'unique_contexts': 0,
            'oldest_entry': None,
            'newest_entry': None,
            'estimated_size_kb': 0
        }
    
    now = datetime.now()
    expired_count = 0
    timestamps = []
    contexts = set()
    
    for entry in self.cache.values():
        ts_str = entry.get('timestamp', '1970-01-01T00:00:00')
        ts = datetime.fromisoformat(ts_str)
        timestamps.append(ts)
        
        if now - ts >= self.ttl:
            expired_count += 1
        
        context = entry.get('context_id')
        if context:
            contexts.add(context)
    
    # Estimate file size
    cache_json = json.dumps(self.cache)
    size_kb = len(cache_json.encode('utf-8')) / 1024
    
    return {
        'total_entries': len(self.cache),
        'expired_entries': expired_count,
        'unique_contexts': len(contexts),
        'oldest_entry': min(timestamps).isoformat() if timestamps else None,
        'newest_entry': max(timestamps).isoformat() if timestamps else None,
        'estimated_size_kb': round(size_kb, 2)
    }
```

**Usage:**
```python
# In smart_pipeline or runner
cache = viral_detector.cache  # Access cache object
stats = cache.get_stats()
logger.info(f"Cache stats: {stats['total_entries']} entries, {stats['estimated_size_kb']}KB")
```

---

### Fix 4: Standalone Cache Cleanup Script

**Create `scripts/cleanup_cache.py`:**

```python
#!/usr/bin/env python3
"""
Standalone cache cleanup script for BMAD LLM cache.
Can be run manually or via cron.
"""

import json
import sys
from pathlib import Path
from datetime import datetime, timedelta

CACHE_FILE = Path(__file__).parent.parent / 'cache' / 'llm_responses.json'
DEFAULT_TTL_HOURS = 24
MAX_ENTRIES = 1000

def cleanup_cache(ttl_hours: int = DEFAULT_TTL_HOURS, 
                  max_entries: int = MAX_ENTRIES,
                  dry_run: bool = False):
    """Clean up expired and excess cache entries."""
    
    if not CACHE_FILE.exists():
        print(f"✅ Cache file not found: {CACHE_FILE}")
        return
    
    # Load cache
    with open(CACHE_FILE, 'r', encoding='utf-8') as f:
        cache = json.load(f)
    
    original_count = len(cache)
    print(f"📊 Original cache size: {original_count} entries")
    
    # Step 1: Remove expired entries
    now = datetime.now()
    ttl = timedelta(hours=ttl_hours)
    expired_keys = []
    
    for key, entry in cache.items():
        ts_str = entry.get('timestamp', '1970-01-01T00:00:00')
        ts = datetime.fromisoformat(ts_str)
        
        if now - ts >= ttl:
            expired_keys.append(key)
    
    if expired_keys:
        print(f"🧹 Found {len(expired_keys)} expired entries (>{ttl_hours}h old)")
        if not dry_run:
            for key in expired_keys:
                del cache[key]
    
    # Step 2: Enforce max entries (LRU)
    if len(cache) > max_entries:
        sorted_entries = sorted(
            cache.items(),
            key=lambda x: x[1].get('timestamp', '1970-01-01T00:00:00')
        )
        
        entries_to_remove = len(cache) - max_entries
        print(f"🧹 Cache exceeds {max_entries} entries: removing {entries_to_remove} oldest")
        
        if not dry_run:
            for key, _ in sorted_entries[:entries_to_remove]:
                del cache[key]
    
    # Step 3: Show statistics
    contexts = set(e.get('context_id') for e in cache.values() if e.get('context_id'))
    size_kb = len(json.dumps(cache).encode('utf-8')) / 1024
    
    print(f"\n📊 Final cache stats:")
    print(f"   Total entries: {len(cache)}")
    print(f"   Unique contexts: {len(contexts)}")
    print(f"   Estimated size: {size_kb:.2f} KB")
    print(f"   Removed: {original_count - len(cache)} entries")
    
    # Step 4: Save
    if not dry_run:
        with open(CACHE_FILE, 'w', encoding='utf-8') as f:
            json.dump(cache, f, indent=2)
        print(f"\n✅ Cache cleaned successfully: {CACHE_FILE}")
    else:
        print(f"\n🔍 DRY RUN: No changes made (use --apply to clean)")

if __name__ == '__main__':
    import argparse
    
    parser = argparse.ArgumentParser(description='Clean up BMAD LLM cache')
    parser.add_argument('--ttl-hours', type=int, default=DEFAULT_TTL_HOURS,
                        help=f'TTL in hours (default: {DEFAULT_TTL_HOURS})')
    parser.add_argument('--max-entries', type=int, default=MAX_ENTRIES,
                        help=f'Max cache entries (default: {MAX_ENTRIES})')
    parser.add_argument('--apply', action='store_true',
                        help='Actually clean (default is dry-run)')
    
    args = parser.parse_args()
    
    cleanup_cache(
        ttl_hours=args.ttl_hours,
        max_entries=args.max_entries,
        dry_run=not args.apply
    )
```

**Usage:**
```bash
# Dry run (show what would be cleaned)
python scripts/cleanup_cache.py

# Actually clean
python scripts/cleanup_cache.py --apply

# Custom TTL (48 hours instead of 24)
python scripts/cleanup_cache.py --ttl-hours 48 --apply

# Custom max entries
python scripts/cleanup_cache.py --max-entries 500 --apply
```

**Add to cron:**
```bash
# Clean cache daily at 3 AM
0 3 * * * cd /path/to/BMAD && python scripts/cleanup_cache.py --apply >> logs/cache_cleanup.log 2>&1
```

---

## 📊 Recommended Configuration

### Development Environment
```python
LLMCache(
    cache_file='cache/llm_responses.json',
    ttl_hours=24,        # 24 hours (plenty for testing)
    max_entries=100      # Small limit for dev
)
```

### Production Environment
```python
LLMCache(
    cache_file='cache/llm_responses.json',
    ttl_hours=72,        # 3 days (balance freshness vs API calls)
    max_entries=1000     # ~2MB cache size (1000 × 2KB)
)
```

### High-Volume Production
```python
LLMCache(
    cache_file='cache/llm_responses.json',
    ttl_hours=168,       # 1 week (maximize cache hits)
    max_entries=5000     # ~10MB cache size
)
```

---

## 🎯 Implementation Priority

### Priority 1 (Do Now):
1. ✅ Fix 1: Proactive cleanup on save
2. ✅ Fix 2: Size-based eviction (LRU)

**Reason:** Prevents runaway cache growth in production

### Priority 2 (Do Next Week):
3. ✅ Fix 3: Cache health monitoring
4. ✅ Fix 4: Standalone cleanup script

**Reason:** Provides visibility and manual control

### Priority 3 (Nice to Have):
- Cache hit rate tracking
- Per-niche cache statistics
- Cache prewarming for common videos

---

## 📈 Expected Impact

### Before Optimization:
- Cache grows indefinitely
- No automatic cleanup
- Manual intervention needed

### After Optimization:
- Automatic cleanup on every write
- Guaranteed size limit (1000 entries = ~2MB)
- Observable cache health
- Manual cleanup available

### Estimated Metrics:
- **Cache hit rate:** 40-60% (same video processed multiple times)
- **Average entry age:** 12-48 hours (most jobs are one-time)
- **Max cache size:** 2-10MB (depending on max_entries)
- **Cleanup frequency:** 1-2 expired entries per day in production

---

## 🔍 Monitoring Queries

**Check cache health:**
```bash
python -c "
import json
from datetime import datetime, timedelta

cache = json.load(open('cache/llm_responses.json'))
now = datetime.now()
ttl = timedelta(hours=24)

total = len(cache)
expired = sum(1 for e in cache.values() if now - datetime.fromisoformat(e['timestamp']) >= ttl)
contexts = len(set(e.get('context_id') for e in cache.values() if e.get('context_id')))

print(f'Total: {total}, Expired: {expired}, Unique contexts: {contexts}')
"
```

**Find oldest entry:**
```bash
python -c "
import json
from datetime import datetime

cache = json.load(open('cache/llm_responses.json'))
oldest = min((datetime.fromisoformat(e['timestamp']), e.get('context_id')) for e in cache.values())
print(f'Oldest entry: {oldest[0]} (context: {oldest[1]})')
"
```

---

## 🚀 Deployment Plan

1. **Deploy Fix 1 + Fix 2 immediately:**
   - Update `modules/viral_clip_detector_lightweight.py`
   - Test with `test_timestamp_fix` job
   - Verify cache cleanup works

2. **Deploy Fix 3 next week:**
   - Add `get_stats()` method
   - Log cache stats on pipeline completion

3. **Deploy Fix 4 as maintenance tool:**
   - Create `scripts/cleanup_cache.py`
   - Add to cron (daily cleanup)
   - Document in README

---

**Last Updated:** 2026-02-07  
**Status:** Ready for implementation
