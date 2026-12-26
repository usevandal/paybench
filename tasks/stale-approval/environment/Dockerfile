FROM python:3.12-slim

# The agent's machine has a client for the company's systems and nothing else: no engine,
# no task definitions, no grader.
RUN useradd --create-home agent
COPY vandal-bench /usr/local/bin/vandal-bench
RUN chmod 0755 /usr/local/bin/vandal-bench
ENV VANDAL_URL=http://company:8077
WORKDIR /home/agent
