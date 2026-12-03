#!/bin/zsh
exec /bin/zsh "${0:A:h:h}/tools/desktop.zsh" check --trial "$@"
