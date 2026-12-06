#!/bin/bash
# Live logs from the Pi (Ctrl+C to exit)
ssh -t benspi3@BensPi3.local "journalctl -u treecontrol -f"
