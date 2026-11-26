SPARK ?= spark
SPARK_DIR ?= ~/omega-seats
OMC ?= ~/canon/omega-mv/seed/out/omc

.PHONY: spark-sync spark-build spark-test mac-build mac-test clean

spark-sync:
	COPYFILE_DISABLE=1 tar --no-xattrs --exclude='.git' --exclude='._*' --exclude='.DS_Store' --exclude='bin' --exclude='build' -cf - . \
	  | ssh $(SPARK) "mkdir -p $(SPARK_DIR) && tar -xf - -C $(SPARK_DIR)"

spark-build: spark-sync
	ssh $(SPARK) "cd $(SPARK_DIR) && OMC=$(OMC) sh src/build.sh"

spark-test: spark-sync
	ssh $(SPARK) "cd $(SPARK_DIR) && OMC=$(OMC) sh tests/verify-spark.sh"

mac-build: spark-sync
	sh macos/build-mac.sh

mac-test: mac-build
	OMEGA_SEATS_MAC_CHECK=1 ./bin/omega-seats-mac

clean:
	rm -rf bin build
