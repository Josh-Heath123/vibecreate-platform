// See control.h. Copied as is by VibeCreate.
#include "control.h"

#include <ctype.h>
#include <stdlib.h>
#include <string.h>

namespace control {

namespace {

const char* skip_spaces(const char* p) {
  while (*p == ' ' || *p == '\t') ++p;
  return p;
}

bool is_name_char(char c) {
  return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_';
}

}  // namespace

bool parse_command(const char* line, Command* out) {
  const char* p = skip_spaces(line);
  size_t length = 0;
  while (is_name_char(*p)) {
    if (length == kMaxName) return false;
    out->name[length++] = *p++;
  }
  out->name[length] = '\0';
  if (length == 0) return false;
  if (*p != '\0' && *p != ' ' && *p != '\t') return false;
  p = skip_spaces(p);
  out->has_value = false;
  out->value = 0;
  if (*p == '\0') return true;
  char* end = nullptr;
  long value = strtol(p, &end, 10);
  if (end == p) return false;
  if (*skip_spaces(end) != '\0') return false;
  out->has_value = true;
  out->value = value;
  return true;
}

bool command_is(const Command& command, const char* name) {
  return strcmp(command.name, name) == 0;
}

long clamp(long value, long low, long high) {
  if (value < low) return low;
  if (value > high) return high;
  return value;
}

bool LineBuffer::push(char c) {
  if (complete_) {
    length_ = 0;
    overflowed_ = false;
    complete_ = false;
  }
  if (c == '\r') return false;
  if (c == '\n') {
    buffer_[length_] = '\0';
    complete_ = true;
    return true;
  }
  if (length_ == kMaxLine) {
    overflowed_ = true;
    return false;
  }
  buffer_[length_++] = c;
  buffer_[length_] = '\0';
  return false;
}

}  // namespace control
