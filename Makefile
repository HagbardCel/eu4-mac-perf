# Build, test and run the migration loop (docs/operation.md).
PYTHON ?= python3.14
CONFIG ?= tools/loop.json

.PHONY: build observer test shadow loop

.build/%/build.ninja:
	cmake -S . -B .build/$* -G Ninja -DCMAKE_OSX_ARCHITECTURES=$* -DCMAKE_BUILD_TYPE=Release

build: .build/arm64/build.ninja .build/x86_64/build.ninja
	cmake --build .build/arm64
	cmake --build .build/x86_64

# What the loop launches with; it builds the shadow libraries itself.
observer: .build/x86_64/build.ninja
	cmake --build .build/x86_64 --target eu4-gl-capture eu4-window-probe

test: build
	$(PYTHON) -m unittest discover -s tests

# Shows where G and Metal stand; changes nothing.
shadow: observer
	$(PYTHON) -m tools.shadow_loop $(CONFIG) --no-agent

loop: observer
	./agent/provision.sh
	$(PYTHON) -m tools.shadow_loop $(CONFIG)
