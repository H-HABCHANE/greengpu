#!/bin/bash
# PrologSlurmctld et EpilogSlurmctld : un fichier local, aucun accès réseau, et toujours un code 0,
# car un prologue en échec remet le job en file.
umask 022
spool=${GREENGPU_SPOOL:-/var/spool/greengpu}
cluster=$(printf %s "${SLURM_CLUSTER_NAME:-cluster}" | tr -cd 'A-Za-z0-9_-')
job=${SLURM_JOB_ID//[^0-9]/}
restart=${SLURM_RESTART_COUNT//[^0-9]/}
restart=${restart:-0}
extra=
if [ "$SLURM_SCRIPT_CONTEXT" = epilog_slurmctld ]; then
  state=FINISHED
  code=${SLURM_JOB_EXIT_CODE//[^0-9]/}   # format de wait(2) : code * 256 + signal
  code=${code:-0}
  extra=",\"exit_code\":$((code >> 8)),\"signal\":$((code & 127))"
else
  state=STARTED
fi
id="$cluster.$job.$restart.$state"
if [ -n "$job" ] && (set -o noclobber; : > "$spool/seen/$id") 2>/dev/null; then
  printf '{"cluster":"%s","job_id":%s,"restart":%s,"state":"%s","ts":%s%s}' \
    "$cluster" "$job" "$restart" "$state" "$EPOCHREALTIME" "$extra" > "$spool/tmp/$id" &&
    mv "$spool/tmp/$id" "$spool/new/$id"
fi
exit 0
