PYTHON ?= python3.14
CONFIG ?= tools/loop.json

.PHONY: build launch-files test shadow loop

.build/%/build.ninja:
	cmake -S . -B .build/$* -G Ninja -DCMAKE_OSX_ARCHITECTURES=$* -DCMAKE_BUILD_TYPE=Release

build: .build/arm64/build.ninja .build/x86_64/build.ninja
	cmake --build .build/arm64
	cmake --build .build/x86_64

# What a launch needs; the loop builds the shadow libraries itself.
launch-files: .build/x86_64/build.ninja .build/arm64/build.ninja
	cmake --build .build/x86_64 --target eu4-gl-capture eu4-window-probe
	cmake --build .build/arm64 --target eu4-gl-host

test: build
	$(PYTHON) -m unittest discover -s tests

# Shows where G and Metal stand; changes nothing.
shadow: launch-files
	$(PYTHON) -m tools.shadow_loop $(CONFIG) --no-agent

loop: launch-files
	./agent/provision.sh
	$(PYTHON) -m tools.shadow_loop $(CONFIG)
