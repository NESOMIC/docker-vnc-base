#!/usr/bin/env bash
# Fails the build if VirtualGL is not installed: GPU Slicer sessions run Slicer under vglrun
# (docker-slicer slicer-launcher.sh); without it they silently fall back to software rendering.
set -euxo pipefail
BUILD_ARCH=$(uname -p)

if [ "$DISTRO" = "ubuntu" ]; then
  #install virtualgl
  #wget https://sourceforge.net/projects/virtualgl/files/2.6.95%20%283.0rc1%29/virtualgl_2.6.95_amd64.deb -P /tmp

  if [[ "${BUILD_ARCH}" =~ ^aarch64$ ]] ; then
    apt-get update && apt-get install -y --no-install-recommends \
        libxau6 libxdmcp6 libxcb1 libxext6 libx11-6
    apt-get update && apt-get install -y --no-install-recommends \
        libglvnd0 libgl1 libglx0 libegl1 libgles2

    apt-get install -y $INST_SCRIPTS/virtualgl/virtualgl_*arm64.deb
  else
    # 64-bit only: Slicer and Transformer4 are 64-bit, so no i386 GL stack (it was ~250 MB with its own LLVM).
    apt-get update && apt-get install -y --no-install-recommends \
        libxau6 libxdmcp6 libxcb1 libxext6 libx11-6 \
        libglvnd0 libgl1 libglx0 libegl1 libgles2
    apt-get install -y $INST_SCRIPTS/virtualgl/virtualgl_*amd64.deb
  fi

  test -x /usr/bin/vglrun && test -x /opt/VirtualGL/bin/vglrun
  rm -rf $INST_SCRIPTS/virtualgl/
fi
