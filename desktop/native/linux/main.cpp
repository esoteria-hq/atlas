#include <signal.h>

#include <iostream>
#include <string>

#include "app_commands.hpp"
#include "json.hpp"

int main(int argc, char** argv) {
  signal(SIGPIPE, SIG_IGN);
  signal(SIGCHLD, SIG_IGN);

  if (argc > 1) {
    std::cerr << "Usage: atlas-helper (reads line-delimited JSON on stdin)\n"
              << "Unsupported CLI subcommand: " << argv[1] << "\n";
    return 2;
  }

  std::ios::sync_with_stdio(false);
  std::cin.tie(nullptr);

  atlas::CommandDispatcher dispatcher;
  std::string line;
  while (std::getline(std::cin, line)) {
    if (!line.empty() && line.back() == '\r') line.pop_back();
    if (line.empty()) continue;

    auto parsed = atlas::Json::parse(line);
    atlas::Json reply = parsed ? dispatcher.handle(*parsed) : atlas::error_reply("bad_request");
    std::cout << reply.dump() << '\n' << std::flush;
  }
  return 0;
}
