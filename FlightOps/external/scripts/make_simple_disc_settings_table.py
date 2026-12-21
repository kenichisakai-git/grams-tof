#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from petsys import daqd, config
from copy import deepcopy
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

def make_simple_disc_settings_table(config_path, vth_t1, vth_t2, vth_e, output_path):
    print("make_simple_disc_settings_table called with:", config_path, vth_t1, vth_t2, vth_e, output_path)

    # Validate before touching any file
    for name, value in (("vth_t1", vth_t1), ("vth_t2", vth_t2), ("vth_e", vth_e)):
        if value < VTH_MIN or value > VTH_MAX:
            print("[make_simple_disc_settings_table] Error: %s=%d is out of range [%d, %d]" %
                  (name, value, VTH_MIN, VTH_MAX))
            return False

    cfg = config.ConfigFromFile(config_path, loadMask=config.LOAD_DISC_CALIBRATION)
    channels = list(cfg.getCalibratedDiscChannels())
    if not channels:
        print("[make_simple_disc_settings_table] Error: no calibrated channels found")
        return False

    # Keep the previous table so that it can be restored
    if os.path.exists(output_path):
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = "%s.bak_%s" % (output_path, stamp)
        shutil.copy2(output_path, backup_path)
        print("[make_simple_disc_settings_table] Backup saved to %s" % backup_path)

    # Write via a temporary file and rename, so a failure never leaves a half-written table
    dir_name = os.path.dirname(os.path.abspath(output_path))
    fd, tmp_path = tempfile.mkstemp(prefix=".disc_settings_", suffix=".tmp", dir=dir_name)
    try:
        with os.fdopen(fd, "w") as outputFile:
            outputFile.write("#portID\tslaveID\tchipID\tchannelID\tvth_t1\tvth_t2\tvth_e\n")
            for portID, slaveID, chipID, channelID in channels:
                outputFile.write("%d\t%d\t%d\t%d\t%d\t%d\t%d\n" %
                                 (portID, slaveID, chipID, channelID, vth_t1, vth_t2, vth_e))
        os.replace(tmp_path, output_path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise

    print("[make_simple_disc_settings_table] Done.")
    return True

def safe_make_simple_disc_settings_table(config_path, vth_t1, vth_t2, vth_e, output_path):
    try:
        return make_simple_disc_settings_table(config_path, vth_t1, vth_t2, vth_e, output_path)
    except Exception as e:
        print("[Python] Caught exception:", e)
        if os.environ.get("DEBUG"):
            traceback.print_exc()
        return False

def main():
    parser = argparse.ArgumentParser(description='Make a simple SiPM discriminator voltage table')
    parser.add_argument("--config", type=str, required=True, help="Configuration file")
    parser.add_argument("--vth_t1", type=int, required=True, help="Discriminator T1 (DAC above zero)")
    parser.add_argument("--vth_t2", type=int, required=True, help="Discriminator T2 (DAC above zero)")
    parser.add_argument("--vth_e", type=int, required=True, help="Discriminator E (DAC above zero)")
    parser.add_argument("-o", type=str, required=True, help="Output file")
    args = parser.parse_args()

    safe_make_simple_disc_settings_table(args.config, args.vth_t1, args.vth_t2, args.vth_e, args.o)

if __name__ == '__main__' and not hasattr(sys, '_called_from_c'):
    main()

