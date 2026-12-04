#pragma once

#include <istream>
#include <ostream>

namespace eu4::experiment {

// Candidate-owned typed function experiment adapters. The trusted host and
// comparison remain independent; a new function adds a typed case here.
int run(std::istream &in, std::ostream &out);

}  // namespace eu4::experiment
