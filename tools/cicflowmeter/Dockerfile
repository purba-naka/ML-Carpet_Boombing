FROM eclipse-temurin:8-jdk-jammy AS build
RUN apt-get update && apt-get install -y --no-install-recommends git maven unzip curl ca-certificates && rm -rf /var/lib/apt/lists/*
RUN curl -sL https://services.gradle.org/distributions/gradle-4.10.3-bin.zip -o /g.zip && unzip -q /g.zip -d /opt && rm /g.zip
ENV PATH=/opt/gradle-4.10.3/bin:$PATH
WORKDIR /src
RUN git clone https://github.com/ahlashkari/CICFlowMeter.git . && git log -1 --format=%H > /COMMIT
RUN mvn -q install:install-file -Dfile=jnetpcap/linux/jnetpcap-1.4.r1425/jnetpcap.jar \
      -DgroupId=org.jnetpcap -DartifactId=jnetpcap -Dversion=1.4.1 -Dpackaging=jar
RUN gradle --no-daemon installDist && cp -r build/install/CICFlowMeter /opt/CICFlowMeter-4.0

FROM eclipse-temurin:8-jre-jammy
RUN apt-get update && apt-get install -y --no-install-recommends libpcap0.8 && rm -rf /var/lib/apt/lists/* \
    && ln -sf /usr/lib/x86_64-linux-gnu/libpcap.so.0.8 /usr/lib/x86_64-linux-gnu/libpcap.so
COPY --from=build /opt/CICFlowMeter-4.0 /opt/cfm
COPY --from=build /COMMIT /opt/cfm/COMMIT
WORKDIR /opt/cfm/bin
ENTRYPOINT ["./cfm"]
