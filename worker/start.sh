#!/bin/sh
set -eu
python -m worker.prepare_models
if [ "${TRANSLATION_ENGINE:-argos}" = 'indictrans2' ]; then
  python -m worker.prepare_indictrans2
fi
exec python -m worker.main
