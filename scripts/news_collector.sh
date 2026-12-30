#!/bin/sh
# Keeps the news collector running on roompc: cron calls this every 5 minutes, the lock lets only one copy live.
# Everything stays inside the project folder.
P="$HOME/.work/research/news-agent"
cd "$P/code" || exit 1
RES_OPTIONS=timeout:1 exec flock -n "$P/data/collector.lock" "$HOME/.work/shared/envs/news-agent/bin/python" -m vektorix.adapters.news.collect run "$P/data/collect" --ai >> "$P/logs/collect.log" 2>&1
