# GStreamer 1.28 asks for Meson 1.4, scarthgap has 1.3.1. All it uses from 1.4
# is full_path() on the sources listed for its documentation, which isn't built.
do_configure:prepend() {
    find ${S} -name meson.build -exec sed -i \
        -e "s/meson_version : '>= 1.4'/meson_version : '>= 1.3'/" \
        -e "s/doc_sources += s.full_path()/doc_sources += []/" {} +
}

# meta-xilinx set it for its 1.22 packages: without it 1.28 would count as older
PE = "1"
