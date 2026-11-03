# The container build of the specialist, used by `uv run deploy.py --local-build`.
# The default deploy is AgentCore direct code deployment, which needs no Docker. Use this
# for a dependency that a wheel-only zip cannot hold: a system package, a non-Python
# binary, or a package that ships only a source distribution.
#
# AgentCore Runtime runs arm64, so the platform is pinned here and in the CDK asset.
FROM --platform=linux/arm64 public.ecr.aws/docker/library/python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY agent.py .

# A2A servers on AgentCore Runtime listen on 9000, not the HTTP protocol's 8080.
EXPOSE 9000

CMD ["python", "agent.py"]
