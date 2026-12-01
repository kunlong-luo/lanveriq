# L2B-24/25. Disposable Ubuntu24 polkitd/dbus-python lab image, not a distributable component.
# Packages are acquired ONLY during docker build; runtime has --network none.
FROM ubuntu@sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b
ENV DEBIAN_FRONTEND=noninteractive
# Native bounded transport retries only during CI image acquisition.
# A failed index refresh must not fall back to stale package metadata.
RUN apt-get -o Acquire::Retries=3 -o Acquire::http::Timeout=15 -o Acquire::https::Timeout=15 -o APT::Update::Error-Mode=any update \
    && apt-get -o Acquire::Retries=3 -o Acquire::http::Timeout=15 -o Acquire::https::Timeout=15 install -y --no-install-recommends dbus polkitd util-linux python3-dbus python3-gi libglib2.0-bin \
    && rm -rf /var/lib/apt/lists/*
# The review policy is mounted read-only into /mnt, NEVER shipped as a product.
