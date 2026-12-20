#!/bin/sh
# First-start init: runs against the temporary PostgreSQL from the official
# entrypoint. Generates the TLS cert and initialises users/database/HBA.
python3 /usr/local/bin/ensure-cert.py
python3 /usr/local/bin/pgmanager-init.py
