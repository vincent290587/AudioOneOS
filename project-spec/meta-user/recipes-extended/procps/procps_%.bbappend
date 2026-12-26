# Free memory kept back for the network driver, which can't wait for more. The
# default of 3.5 MB ran out once while Spotify was playing (2026-12-26).
do_configure:append() {
    echo "vm.min_free_kbytes = 16384" >> ${WORKDIR}/sysctl.conf
}
