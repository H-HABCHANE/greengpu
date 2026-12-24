FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends slurmctld slurmd slurm-client munge python3 python3-pip \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml README.md /src/
COPY src /src/src
RUN pip install --no-cache-dir --break-system-packages "/src[events]"
COPY deploy/slurm/slurm.conf /etc/slurm/slurm.conf
COPY deploy/slurm/job-event.sh /opt/greengpu/job-event.sh
COPY deploy/slurm/start.sh /start.sh
RUN echo "CgroupPlugin=cgroup/v1" > /etc/slurm/cgroup.conf
CMD ["/start.sh"]
