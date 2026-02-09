# tca_plugin_infer
A TCA plugin for [infer](https://github.com/facebook/infer).

## 依赖

- [infer-linux64](https://github.com/facebook/infer/releases/download/v0.15.0/infer-linux64-v0.15.0.tar.xz)

## 使用
- 部署好TCA
- 下载本插件
- 在TCA上加载本插件的[工具JSON](config)
- 在TCA上的节点管理页面上，给节点添加本插件的工具进程
- 在待分析的TCA项目的分析方案中，添加本插件的规则，然后启动任务即可

## 更新 config 文件
1. 下载并指定工具对应版本源代码目录位置
2. 执行以下命令
```bash
python src/update.py -i <源代码目录>
```
