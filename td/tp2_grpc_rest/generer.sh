#!/bin/sh
# Génère cotisations_pb2.py (messages), cotisations_pb2_grpc.py (souche et servicer)
# et cotisations_pb2.pyi (types) à partir de cotisations.proto.
# Ces fichiers ne sont pas versionnés (.gitignore) : relancer ce script après chaque clone.
set -e
cd "$(dirname "$0")"
python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. --pyi_out=. cotisations.proto
echo "Code généré : cotisations_pb2.py, cotisations_pb2_grpc.py, cotisations_pb2.pyi"
