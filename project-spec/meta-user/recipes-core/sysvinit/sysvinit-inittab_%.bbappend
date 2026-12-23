# The caretaker (recipes-user/caretaker) watches the services; init watches it.
do_install:append() {
    echo "ct:5:respawn:/usr/bin/caretaker" >> ${D}${sysconfdir}/inittab
}
