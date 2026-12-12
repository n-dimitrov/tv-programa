#!/bin/bash
# Interactive monthly archive: zips a month of daily program files into
# data/archive/YYYY-MM.zip in cloud storage, optionally regenerating the Oscar
# monthly summary first and removing the originals afterwards.
#
# Usage: ./scripts/archive-month.sh

set -e

source "$(dirname "$0")/cloud-env.sh"

python scripts/archive_month.py
