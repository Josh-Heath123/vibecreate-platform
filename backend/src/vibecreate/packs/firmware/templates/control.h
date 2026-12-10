// Command parsing and clamping: plain C++ with no Arduino dependency, so the host
// tests (pio test -e native) run it unchanged. Copied as is by VibeCreate.
#pragma once

#include <stddef.h>

namespace control {

const size_t kMaxName = 15;
const size_t kMaxLine = 63;

// One command line: a name, optionally followed by one integer ("grip 90", "read").
struct Command {
  char name[kMaxName + 1];
  bool has_value;
  long value;
};

// Parses a line into a command. Surrounding spaces are ignored. Returns false for an
// empty line, a name that is too long or not lowercase letters, digits and '_', a value
// that is not an integer, or anything after the value.
bool parse_command(const char* line, Command* out);

// True if the command has this name.
bool command_is(const Command& command, const char* name);

// Limits value to [low, high].
long clamp(long value, long low, long high);

// Collects characters into lines. push() returns true when a line is complete ('\n';
// '\r' is ignored); line() is then valid until the next push(). Characters past
// kMaxLine are dropped, and such a line is reported as overflowed.
class LineBuffer {
 public:
  bool push(char c);
  const char* line() const { return buffer_; }
  bool overflowed() const { return overflowed_; }

 private:
  char buffer_[kMaxLine + 1] = {0};
  size_t length_ = 0;
  bool overflowed_ = false;
  bool complete_ = false;
};

}  // namespace control
