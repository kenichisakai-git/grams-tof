#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import datetime
import os
import shutil
import sys
import tempfile
import traceback

# Discriminator DAC is 6 bit (PETsys TOFPET2)
VTH_MIN = 0
VTH_MAX = 63

# Sentinel meaning "unchanged" (for vth_*) or "all" (for ID selectors)
UNSET = -1

HEADER = "#portID\tslaveID\tchipID\tchannelID\tvth_t1\tvth_t2\tvth_e\n"


def _validate_vth(name, value):
    if value == UNSET:
        return True
    if value < VTH_MIN or value > VTH_MAX:
        print("[set_disc_threshold] Error: %s=%d is out of range [%d, %d]" %
              (name, value, VTH_MIN, VTH_MAX))
        return False
    return True


def _read_table(table_path):
    """Read the disc settings table into a list of [port, slave, chip, ch, t1, t2, e]."""
    rows = []
    with open(table_path, "r") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) < 7:
                raise ValueError("Malformed line in %s: '%s'" % (table_path, line))
            rows.append([int(x) for x in parts[:7]])
    return rows


def _write_table_atomic(table_path, rows):
    """Write via a temporary file and rename, so a failure never leaves a half-written table."""
    dir_name = os.path.dirname(os.path.abspath(table_path))
    fd, tmp_path = tempfile.mkstemp(prefix=".disc_settings_", suffix=".tmp", dir=dir_name)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(HEADER)
            for r in rows:
                f.write("%d\t%d\t%d\t%d\t%d\t%d\t%d\n" % tuple(r))
        os.replace(tmp_path, table_path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise


def _backup_table(table_path):
    """Keep the previous table so that a change can be reverted."""
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = "%s.bak_%s" % (table_path, stamp)
    shutil.copy2(table_path, backup_path)
    print("[set_disc_threshold] Backup saved to %s" % backup_path)


def set_disc_threshold(table_path, vth_t1, vth_t2, vth_e,
                       port_id=UNSET, slave_id=UNSET, chip_id=UNSET, channel_id=UNSET,
                       backup=True):
    print("set_disc_threshold called with:", table_path, vth_t1, vth_t2, vth_e,
          port_id, slave_id, chip_id, channel_id)

    if not os.path.exists(table_path):
        print("[set_disc_threshold] Error: no such file - %s "
              "(create it first with make_simple_disc_settings_table)" % table_path)
        return False

    if vth_t1 == UNSET and vth_t2 == UNSET and vth_e == UNSET:
        print("[set_disc_threshold] Error: nothing to change (all vth values are unset)")
        return False

    for name, value in (("vth_t1", vth_t1), ("vth_t2", vth_t2), ("vth_e", vth_e)):
        if not _validate_vth(name, value):
            return False

    rows = _read_table(table_path)
    selector = (port_id, slave_id, chip_id, channel_id)

    n_changed = 0
    for r in rows:
        # A selector entry of UNSET matches every ID at that level
        if any(s != UNSET and s != ident for s, ident in zip(selector, r[:4])):
            continue
        if vth_t1 != UNSET:
            r[4] = vth_t1
        if vth_t2 != UNSET:
            r[5] = vth_t2
        if vth_e != UNSET:
            r[6] = vth_e
        n_changed += 1

    if n_changed == 0:
        print("[set_disc_threshold] Error: no channel matches selector "
              "port=%d slave=%d chip=%d channel=%d" % selector)
        return False

    # A scan rewrites the table at every point, so it can disable the backup
    if backup:
        _backup_table(table_path)
    _write_table_atomic(table_path, rows)
    print("[set_disc_threshold] Updated %d channel(s) in %s" % (n_changed, table_path))
    return True


def safe_set_disc_threshold(table_path, vth_t1, vth_t2, vth_e,
                            port_id=UNSET, slave_id=UNSET, chip_id=UNSET, channel_id=UNSET,
                            backup=True):
    try:
        return set_disc_threshold(table_path, vth_t1, vth_t2, vth_e,
                                  port_id, slave_id, chip_id, channel_id, backup)
    except Exception as e:
        print("[Python] Caught exception:", e)
        if os.environ.get("DEBUG"):
            traceback.print_exc()
        return False


def load_disc_settings(table_path, source_path):
    """Replace the whole disc settings table with the contents of source_path (validated)."""
    print("load_disc_settings called with:", table_path, source_path)

    if not os.path.exists(source_path):
        print("[set_disc_threshold] Error: no such file - %s" % source_path)
        return False

    new_rows = _read_table(source_path)
    if not new_rows:
        print("[set_disc_threshold] Error: %s has no data rows" % source_path)
        return False

    new_keys = set()
    for r in new_rows:
        key = tuple(r[:4])
        if key in new_keys:
            print("[set_disc_threshold] Error: duplicate channel %s in %s" % (key, source_path))
            return False
        new_keys.add(key)
        for name, value in zip(("vth_t1", "vth_t2", "vth_e"), r[4:7]):
            if not _validate_vth(name, value) or value == UNSET:
                print("[set_disc_threshold] Error: invalid %s=%d for channel %s" % (name, value, key))
                return False

    if os.path.exists(table_path):
        # The new table must cover every channel of the current one,
        # otherwise the DAQ fails at config load for the missing channels
        missing = set(tuple(r[:4]) for r in _read_table(table_path)) - new_keys
        if missing:
            print("[set_disc_threshold] Error: %s lacks %d channel(s) present in the current table "
                  "(e.g. %s)" % (source_path, len(missing), sorted(missing)[0]))
            return False
        _backup_table(table_path)

    _write_table_atomic(table_path, new_rows)
    print("[set_disc_threshold] Loaded %d channel(s) from %s into %s" %
          (len(new_rows), source_path, table_path))
    return True


def safe_load_disc_settings(table_path, source_path):
    try:
        return load_disc_settings(table_path, source_path)
    except Exception as e:
        print("[Python] Caught exception:", e)
        if os.environ.get("DEBUG"):
            traceback.print_exc()
        return False


def main():
    parser = argparse.ArgumentParser(
        description="Update discriminator thresholds in an existing disc settings table. "
                    "Omit a vth option to leave it unchanged; omit an ID option to match all.")
    parser.add_argument("--table", type=str, required=True, help="Disc settings table (tsv) to update")
    parser.add_argument("--from_file", type=str, default=None,
                        help="Replace the whole table with this file (other options are ignored)")
    parser.add_argument("--vth_t1", type=int, default=UNSET, help="Discriminator T1 (DAC)")
    parser.add_argument("--vth_t2", type=int, default=UNSET, help="Discriminator T2 (DAC)")
    parser.add_argument("--vth_e", type=int, default=UNSET, help="Discriminator E (DAC)")
    parser.add_argument("--port", type=int, default=UNSET, help="Select portID (default: all)")
    parser.add_argument("--slave", type=int, default=UNSET, help="Select slaveID (default: all)")
    parser.add_argument("--chip", type=int, default=UNSET, help="Select chipID (default: all)")
    parser.add_argument("--channel", type=int, default=UNSET, help="Select channelID (default: all)")
    args = parser.parse_args()

    if args.from_file:
        sys.exit(0 if safe_load_disc_settings(args.table, args.from_file) else 1)

    ok = safe_set_disc_threshold(args.table, args.vth_t1, args.vth_t2, args.vth_e,
                                 args.port, args.slave, args.chip, args.channel)
    sys.exit(0 if ok else 1)


if __name__ == '__main__' and not hasattr(sys, '_called_from_c'):
    main()
