#!/bin/sh
iptables -A OUTPUT -j DROP 2>/dev/null || true
exec python3 /sandbox/entrypoint.py
