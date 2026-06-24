import docker

client = docker.from_env()
result = client.containers.run(
    image="caace-sandbox:latest",
    command=["python3", "/sandbox/entrypoint.py"],
    environment={"INPUT_PAYLOAD": '{"formula_type":"BUYBACK","params":{"buyback_price":"3150","current_market_price":"2890.50","acceptance_ratio_estimate":"0.64","days_to_close":"21"}}'},
    network_mode="none",
    mem_limit="256m",
    remove=True,
    stdout=True,
    stderr=True
)
print(result.decode("utf-8").strip())
