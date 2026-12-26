#!/usr/bin/env bash
# Build a test-only XMPCore client from an existing public SDK checkout.
# No Adobe applications, accounts or photo catalogs are required.
set -euo pipefail
if [[ $# != 2 || -e "$2" || -L "$2" ]]; then
  echo "Usage: $0 path/to/XMP-Toolkit-SDK path/to/new-test-binary" >&2
  exit 2
fi
revision=7093513bd3caaad29da01db0f275d88a39d6bcc2
git -C "$1" cat-file -e "$revision^{commit}"
work=$(mktemp -d)
trap 'rm -r "$work"' EXIT
git -C "$1" archive "$revision" public/include XMPCommon XMPCore source third-party/zuid build | tar -x -C "$work"
mkdir -p "$work/third-party/expat/lib"
ln -s "$(xcrun --show-sdk-path)/usr/include/expat.h" "$work/third-party/expat/lib/expat.h"
cat > "$work/Makefile" <<'MAKE'
CXX=clang++
CXXFLAGS=-std=c++17 -DMAC_ENV=1 -DXMP_StaticBuild=1 -DENABLE_CPP_DOM_MODEL=0 -DXMP_COMPONENT_INT_NAMESPACE=AdobeXMPCore_Int -I. -Ipublic/include -w
src=$(wildcard XMPCore/source/WXMP*.cpp XMPCore/source/XMP*.cpp third-party/zuid/interfaces/*.cpp) \
    XMPCore/source/CoreObjectFactoryImpl.cpp XMPCore/source/ExpatAdapter.cpp XMPCore/source/ParseRDF.cpp \
    source/UnicodeConversions.cpp source/XML_Node.cpp source/XMP_LibUtils.cpp
lib.a: $(src:.cpp=.o)
	ar -rcs $@ $^
MAKE
make -s -C "$work" -j4
xcrun clang++ -std=c++17 -DMAC_ENV=1 -DXMP_StaticBuild=1 -DENABLE_CPP_DOM_MODEL=0 \
    -I"$work" -I"$work/public/include" "$(dirname "$0")/verify-adobe-xmp.cpp" \
    "$work/lib.a" -lexpat -framework CoreFoundation -o "$2"
