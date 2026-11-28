@echo off
echo ===================================================
echo Stopping any legacy monitoring containers...
docker stop cyber-viper-cadvisor cyber-viper-prometheus cyber-viper-grafana >nul 2>&1
echo Starting Universal Prometheus ^& Grafana Stack...
echo ===================================================
docker compose up -d
echo.
echo ===================================================
echo Monitoring Stack is Ready!
echo Prometheus:   http://localhost:9090
echo Grafana:      http://localhost:3000 (admin / admin)
echo Alertmanager: http://localhost:9093
echo ===================================================
pause
