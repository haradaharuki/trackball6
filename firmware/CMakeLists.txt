zephyr_library()
zephyr_library_sources(src/trackball.c src/motion.c)
zephyr_include_directories(${APPLICATION_SOURCE_DIR}/include include)
