#!/bin/sh
set -e

SERVICE_DIR="$1"
OUT="$SERVICE_DIR/app/grpc_gen"

mkdir -p "$OUT"
python -m grpc_tools.protoc -I proto --python_out="$OUT" --grpc_python_out="$OUT" proto/auth.proto
sed -i 's/^import auth_pb2 as/from app.grpc_gen import auth_pb2 as/' "$OUT/auth_pb2_grpc.py"
touch "$OUT/__init__.py"
