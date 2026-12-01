FROM python:3.11@sha256:55c475496e35ad8d898659c85f92b42d3b1c58f25f5d79023baf0840b0b4a462 AS builder

WORKDIR /build
COPY leaderboard-service/requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt


FROM python:3.11-slim@sha256:07d4824036af339fa1b6ef769cc99d9c10a141769538b52b3b597c84f7a7b535

WORKDIR /app
COPY --from=builder /install /usr/local

COPY leaderboard-service/ .
COPY common/events.py .
RUN python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. leaderboard.proto

USER 10001
EXPOSE 50052
CMD ["python", "main.py"]
