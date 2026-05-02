# Skills 管理

安装和管理 AI 驱动的分析技能，扩展 perfetto-cli 的能力。

## 概述

Skills 是可插拔的分析模块，可以从外部源安装。它们在内置命令之外添加新的分析能力。

## 命令

### skills install

从 URL 或本地路径安装技能。

```bash
perfetto-cli skills install <source>
```

### skills list

列出所有已安装的技能。

```bash
perfetto-cli skills list
```

### skills uninstall

移除已安装的技能。

```bash
perfetto-cli skills uninstall <name>
```

## 提示

- Skills 在不修改核心工具的情况下扩展分析能力
- 查看项目仓库获取可用的社区技能
