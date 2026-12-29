cmake_minimum_required(VERSION 3.22)
project(tlsbench LANGUAGES C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

# OPENSSL_ROOT_DIR selects the image's OpenSSL, never the system one.
find_package(OpenSSL 3.5 REQUIRED)

add_executable(tlsbench tlsbench.c)
target_compile_options(tlsbench PRIVATE -Wall -Wextra -Wpedantic -Werror)
target_link_libraries(tlsbench PRIVATE OpenSSL::SSL OpenSSL::Crypto)
install(TARGETS tlsbench RUNTIME DESTINATION bin)
