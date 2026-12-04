module.exports = {
  apps: [
    {
      name: "biconnect-backend",
      script: "backend/.venv/Scripts/python.exe",
      args: "-m uvicorn app.main:app --host 127.0.0.1 --port 8792 --log-level info",
      cwd: "./",
      env: {
        PYTHONPATH: "backend",
        BICONNECT_ENVIRONMENT: "production",
      },
      restart_delay: 5000,
      max_restarts: 10,
      autorestart: true,
      watch: false,
      instances: 1,
      exec_mode: "fork"
    }
  ]
};
