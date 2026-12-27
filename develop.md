# 服务器环境搭建文档

> 
> 系统版本：Ubuntu 22.04 LTS
> 前置前提：服务器网络出站正常；防火墙 / 安全组按规划放行端口；文档面向 `alpha_chain_x` 量化项目部署，区分【基础环境】、【项目部署】、【Nginx 反向代理 + HTTPS】流程，增加故障提示、顺序约束、清理说明，删减冗余，统一命令风格。

> 
## 端口规划参考
| 端口 | 服务 | 说明 |
| ---- | ---- | ---- |
| 22   | SSH  | 服务器远程登录 |
| 80   | Nginx | HTTP，证书自动续期跳转 |
| 443  | Nginx | HTTPS 主入口，前端 + API 反向代理 |
| 3000 | Next.js Web 前端 | 内部端口，不直接对外暴露 |
| 8000 | 主 API 服务 | 后端接口，Nginx 转发 |
| 6379 | Redis | redis缓存,开放后Navicat可连 |
| 5432 | PostgreSQL | 主数据库 ,开放后Navicat可连 |
| 5544 | 接口文档 | 接口文档端口 |

## 一、基础用户与 SSH 配置（不需要可直接跳到第二节）

默认 SSH 端口 22

### 1. 创建业务子账户

```
# 创建带 home 目录用户
sudo useradd -m lstpl
# 设置登录密码
sudo passwd lstpl
# 加入 sudo 管理员组
sudo usermod -aG sudo lstpl
# 指定默认 shell
sudo usermod -s /bin/bash lstpl
# 切换用户
su lstpl
```

### 2. 安装并启用 SSH 服务

```
sudo apt update
sudo apt install openssh-server -y

# 开机自启 + 立即启动
sudo systemctl enable --now ssh
# 查看运行状态
sudo systemctl status ssh

# ufw 放行 ssh
sudo ufw allow 22/tcp
sudo systemctl restart ssh
```

### 3. sshd 基础配置

编辑 `/etc/ssh/sshd_config`

```
sudo vim /etc/ssh/sshd_config
```

按需确认：

```
PasswordAuthentication yes
PubkeyAuthentication yes
```

修改完成保存后重启 ssh：

```
sudo systemctl restart ssh
```

### 4. Windows 端 SSH 免密登录

PowerShell（管理员 / 普通均可）

```
# 生成 ed25519 密钥
ssh-keygen -t ed25519
```

1. 先手动密码登录一次服务器，确认主机指纹，随后 `exit`
```
ssh lstpl@208.87.207.1   手动连接(需要输入yes,并输入密码)
exit
```
2. 推送公钥到服务器：

```
type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh lstpl@208.87.207.1 "mkdir -p ~/.ssh; cat >> ~/.ssh/authorized_keys; chmod 700 ~/.ssh; chmod 600 ~/.ssh/authorized_keys"
```

3. 验证免密：

```
ssh lstpl@208.87.207.1
```

4. 服务器侧 home 目录权限（VSCode 远程连接异常时执行）

```
chmod 750 /home/lstpl
```

### 5. VSCode Remote - SSH 配置

`C:\Users\admin\.ssh\config`

```
Host test
  HostName 208.87.207.1
  Port 22
  User lstpl
```

---

## 二、Docker + Python 开发环境

> 
> 开发模式：容器内运行；基础镜像：`python:3.12.3-slim-bookworm`

### 1. 安装 Docker

安装参考官方文档：[https://docs.docker.com/engine/install/ubuntu/](https://docs.docker.com/engine/install/ubuntu/)

常用镜像快捷命令

```
docker images
docker rmi <镜像ID/名称>
docker exec -it alpha-chain-x bash
```

### 2. 拉取项目代码（服务器内操作）

```
# 生成 github 使用的 ssh 密钥，替换邮箱
ssh-keygen -t ed25519 -C "your-github-email@xxx.com"
# 输出公钥，复制到 GitHub SSH Keys
cat ~/.ssh/id_ed25519.pub
# 测试连通性
ssh -T git@github.com
# 克隆仓库
git clone git@github.com:losttemple68/alpha_chain_x.git
```

### 3. uv 包管理器

```
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.bashrc
uv --version

# 项目目录内创建虚拟环境
uv venv --python 3.12
# 同步全部依赖
uv sync
# 新增依赖
uv add xxx
```

---

## 三、alpha_chain_x 项目标准部署流程

> 
> 前置：Docker、Docker Compose 已安装；当前用户配置好 docker 权限。

### 权限修复（遇到 permission denied 时执行）

```
sudo usermod -aG docker $USER
newgrp docker
```

### 完整部署顺序（严格按顺序）

```
# 1. 拉起主服务（主程序、PostgreSQL、Redis）
./1.start-main.sh

# 2. 数据库迁移建表
uv run alembic upgrade head

# 3. 再次拉起主服务（确保 DB 结构就绪后主程序正常加载）
./1.start-main.sh

# 4. 行情采集服务（K 线持续维护）
./2.start-collector.sh

# 5. 初始化历史 K 线 + 因子指标（回测依赖）
./4.init_market.sh

# 6. 拉起回测服务
./3.start-backtest.sh
```

### 接口文档：
```
http://208.87.207.1:5544/docs
```

说明：

- collector 长期后台运行，一般不需要频繁重启；
- `init_market.sh` 是一次性初始化历史数据；
- 回测服务依赖初始化完成的行情与因子，前端回测时间范围从数据库有效区间读取。

---

## 四、Nginx 配置（HTTPS 反向代理）

> 
> 方案：证书在宿主机生成，Nginx 运行在容器内，统一代理前端、API。

### 1. 宿主机安装 certbot 申请证书

```
sudo apt install nginx certbot python3-certbot-nginx -y

# 签发证书，替换域名
sudo certbot --nginx -d www.gogoalpha.xyz -d gogoalpha.xyz

# 查看证书路径
sudo ls /etc/letsencrypt/live/www.gogoalpha.xyz/
```

> 
> 重要：如果计划使用容器内 nginx 接管 80/443，停止宿主机 nginx，避免端口冲突

```
sudo systemctl stop nginx
sudo systemctl disable nginx

# 排查端口占用
sudo ss -tlnp | grep -E ':80|:443'
# 如有残留进程，按需 kill
sudo kill -QUIT 248722
```

### 2. 证书挂载

容器 nginx 配置 `site.conf` 中 `ssl_certificate` / `ssl_certificate_key` 指向宿主机证书目录，使用 volume 挂载进容器，不要手动复制证书文件（自动续期会失效）。

### 3. 容器 Nginx 管理命令

```
# 启动 nginx 容器
docker compose up -d nginx

# 停止并删除容器
docker compose down nginx

# 仅停止
docker compose stop nginx

# 启动已停止容器
docker compose start nginx
```

---

## 五、补充说明 
打算在本地 wsl 上搭建环境的同学，不太推荐：

1. WSL 需要单独配置代理；
2. Docker 拉取、编译时要使用 WSL 的代理；
3. Docker 内运行的程序还需要桥接 WSL 代理；
4. 本地网格连接容易频繁中断，稳定性差。

整体配置流程繁琐，更建议直接使用服务器进行开发。

## 参考链接

- Docker 官方安装文档：[https://docs.docker.com/engine/install/ubuntu/](https://docs.docker.com/engine/install/ubuntu/)
- Python 官方镜像：[https://hub.docker.com/_/python](https://hub.docker.com/_/python)