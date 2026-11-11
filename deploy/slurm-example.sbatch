#!/bin/bash
#SBATCH --job-name=train-greengpu
#SBATCH --gres=gpu:1
#SBATCH --time=01:00:00
#SBATCH --output=%x-%j.out

# GreenGPU enveloppe la commande : le SLURM_JOB_ID est enregistré dans le rapport.
greengpu run --name "$SLURM_JOB_NAME" \
  --country FR \
  --out "greengpu-$SLURM_JOB_ID.json" \
  --api "${GREENGPU_API:-}" \
  -- python train.py --epochs 10
