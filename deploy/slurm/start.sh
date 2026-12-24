#!/bin/bash
# Rôle selon le nom de la machine : ctld = contrôleur, sinon nœud de calcul.
set -e
# clé munge partagée par un volume, créée au premier démarrage (jamais dans l'image ni dans le dépôt)
if [ "$(hostname)" = ctld ] && [ ! -s /munge/key ]; then
  (umask 077; head -c 1024 /dev/urandom > /munge/key.tmp) && mv /munge/key.tmp /munge/key
fi
until [ -s /munge/key ]; do sleep 0.2; done
install -o munge -g munge -m 400 /munge/key /etc/munge/munge.key
mkdir -p /run/munge && chown munge:munge /run/munge
runuser -u munge -- /usr/sbin/munged
if [ "$(hostname)" = ctld ]; then
  mkdir -p /var/spool/greengpu/{tmp,new,seen,bad} /var/spool/slurmctld
  chown -R slurm:slurm /var/spool/greengpu /var/spool/slurmctld
  exec runuser -u slurm -- slurmctld -D
fi
mkdir -p /var/spool/slurmd
exec slurmd -D
