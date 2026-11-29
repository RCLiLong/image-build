# Registry 定制镜像：根据 /data/registry-config.env 生成存储配置后启动
FROM registry:2.8.3

COPY entrypoint.sh /wib-entrypoint.sh
RUN chmod +x /wib-entrypoint.sh

# /data 由 compose 挂载（只读），用于读取平台下发的 registry-config.env
ENTRYPOINT ["/wib-entrypoint.sh"]
