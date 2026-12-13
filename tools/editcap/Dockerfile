FROM ubuntu:22.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends wireshark-common tcpdump && rm -rf /var/lib/apt/lists/*
ENTRYPOINT ["editcap"]
