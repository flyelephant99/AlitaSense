# Ontop JDBC Driver Drop Zone

放 PostgreSQL JDBC driver jar：

```bash
curl -L -o postgresql-42.7.4.jar \
  https://jdbc.postgresql.org/download/postgresql-42.7.4.jar
```

`docker-compose up` 之前必须有 `postgresql-*.jar` 在本目录，否则 Ontop 启动失败。

`.gitignore` 已经把 `*.jar` 排除（避免 binary 入库），首次 clone 后请按上面命令下载。
