#!/bin/bash -e
# PlumeTV stage for pi-gen: prepare the image rootfs.
if [ ! -d "${ROOTFS_DIR}" ]; then
  copy_previous
fi
