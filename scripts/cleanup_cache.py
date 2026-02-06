#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Standalone cache cleanup script for BMAD LLM cache.
Can be run manually or via cron.

Usage:
    # Dry run (show what would be cleaned)
    python scripts/cleanup_cache.py

    # Actually clean
    python scripts/cleanup_cache.py --apply

    # Custom TTL (48 hours instead of 24)
    python scripts/cleanup_cache.py --ttl-hours 48 --apply

    # Custom max entries
    python scripts/cleanup_cache.py --max-entries 500 --apply
"""

import json
import sys
import io
from pathlib import Path
from datetime import datetime, timedelta

# Fix Windows console encoding
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

CACHE_FILE = Path(__file__).parent.parent / 'cache' / 'llm_responses.json'
DEFAULT_TTL_HOURS = 24
MAX_ENTRIES = 1000

def cleanup_cache(ttl_hours: int = DEFAULT_TTL_HOURS, 
                  max_entries: int = MAX_ENTRIES,
                  dry_run: bool = False):
    """Clean up expired and excess cache entries."""
    
    if not CACHE_FILE.exists():
        print(f"✅ Cache file not found: {CACHE_FILE}")
        print(f"   Nothing to clean.")
        return
    
    # Load cache
    try:
        with open(CACHE_FILE, 'r', encoding='utf-8') as f:
            cache = json.load(f)
    except json.JSONDecodeError:
        print(f"❌ Error: Cache file is corrupted")
        return
    
    original_count = len(cache)
    print(f"📊 Original cache size: {original_count} entries")
    
    # Step 1: Remove expired entries
    now = datetime.now()
    ttl = timedelta(hours=ttl_hours)
    expired_keys = []
    
    for key, entry in cache.items():
        ts_str = entry.get('timestamp', '1970-01-01T00:00:00')
        try:
            ts = datetime.fromisoformat(ts_str)
        except ValueError:
            # Invalid timestamp, mark for removal
            expired_keys.append(key)
            continue
        
        if now - ts >= ttl:
            expired_keys.append(key)
    
    if expired_keys:
        print(f"🧹 Found {len(expired_keys)} expired entries (>{ttl_hours}h old)")
        if not dry_run:
            for key in expired_keys:
                del cache[key]
    else:
        print(f"✅ No expired entries found (TTL: {ttl_hours}h)")
    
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
    else:
        print(f"✅ Cache within size limit ({len(cache)}/{max_entries} entries)")
    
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
    
    parser = argparse.ArgumentParser(
        description='Clean up BMAD LLM cache',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Dry run (show what would be cleaned)
  python scripts/cleanup_cache.py

  # Actually clean
  python scripts/cleanup_cache.py --apply

  # Custom TTL (48 hours instead of 24)
  python scripts/cleanup_cache.py --ttl-hours 48 --apply

  # Custom max entries
  python scripts/cleanup_cache.py --max-entries 500 --apply
        """
    )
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
