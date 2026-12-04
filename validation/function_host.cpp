/* Trusted generic function-experiment host.
 *
 * The typed candidate adapters live in renderer/engine/function_adapters.cpp;
 * the trusted comparison selects the function by the first protocol line. */
#include "../renderer/engine/function_adapters.hpp"

#include <iostream>

int main() {
    return eu4::experiment::run(std::cin, std::cout);
}
