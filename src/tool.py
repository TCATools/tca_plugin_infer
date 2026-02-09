#!/usr/bin/env python
# -*- encoding: utf-8 -*-
# Copyright (c) 2025 THL A29 Limited
#
# This source code file is made available under Apache License
# See LICENSE for details
# ==============================================================================


import re
import os
import sys
import json
import shlex
import fnmatch
import argparse
import subprocess
import multiprocessing

try:
    import xml.etree.cElementTree as ET
except ImportError:
    import xml.etree.ElementTree as ET

import settings


class Tool(object):

    def __init__(self):
        # 其他参数从task_request.json文件获取
        self.params = self.__get_task_params()

    def __parse_args(self):
        """
        解析命令
        :return:
        """
        argparser = argparse.ArgumentParser()
        subparsers = argparser.add_subparsers(dest="command", help="Commands", required=True)
        # 检查在当前机器环境是否可用
        subparsers.add_parser("check", help="检查在当前机器环境是否可用")
        # 执行代码扫描
        subparsers.add_parser("scan", help="执行代码扫描")
        return argparser.parse_args()

    def __get_task_params(self):
        """
        获取需要任务参数
        :return:
        """
        task_request_file = os.environ.get("TASK_REQUEST")

        with open(task_request_file, "r") as rf:
            task_request = json.load(rf)

        task_params = task_request["task_params"]
        task_params["task_dir"] = os.path.abspath(task_request["task_dir"])

        # ------------------------------------------------------------------ #
        # 获取需要扫描的文件列表
        # 此处获取到的文件列表,已经根据项目配置的过滤路径过滤
        # 增量扫描时，从SCAN_FILES获取到的文件列表与从DIFF_FILES获取到的相同
        # ------------------------------------------------------------------ #
        task_params["scan_files"] = os.getenv("SCAN_FILES")

        return task_params

    def __get_dir_files(self, root_dir, want_suffix=""):
        """
        在指定的目录下,递归获取符合后缀名要求的所有文件
        :param root_dir:
        :param want_suffix:
                    str|tuple,文件后缀名.单个直接传,比如 ".py";多个以元组形式,比如 (".h", ".c", ".cpp")
                    默认为空字符串,会匹配所有文件
        :return: list, 文件路径列表
        """
        files = set()
        for dirpath, _, filenames in os.walk(root_dir):
            for f in filenames:
                if f.lower().endswith(want_suffix):
                    fullpath = os.path.join(dirpath, f)
                    files.add(fullpath)
        files = list(files)
        return files

    def __format_str(self, text):
        """
        格式化字符串
        :param text:
        :return:
        """
        text = text.strip()
        if isinstance(text, bytes):
            text = text.decode("utf-8")
        return text.strip("'\"")

    def __run_cmd(self, cmd_args, cwd=None):
        """
        执行命令行
        """
        print("[run cmd] %s" % " ".join(cmd_args))
        p = subprocess.Popen(cmd_args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        (stdoutput, erroutput) = p.communicate()
        stdoutput = self.__format_str(stdoutput)
        erroutput = self.__format_str(erroutput)
        if stdoutput:
            print(">> stdout: %s" % stdoutput)
        if erroutput:
            print(">> stderr: %s" % erroutput)
        return stdoutput, erroutput, p.returncode

    def __check_usable(self):
        """
        检查工具在当前机器环境下是否可用
        """
        # 这里只是一个demo，检查python3命令是否可用，请按需修改为实际检查逻辑
        check_cmd_args = [
            "infer",
            "--version",
        ]
        try:
            stdout, stderr, retcode = self.__run_cmd(check_cmd_args)
        except Exception as err:
            print("tool is not usable: %s" % str(err))
            return False
        return True

    def run(self):
        args = self.__parse_args()
        if args.command == "check":
            print(">> check tool usable ...")
            is_usable = self.__check_usable()
            result_path = "check_result.json"
            if os.path.exists(result_path):
                os.remove(result_path)
            with open(result_path, "w") as fp:
                data = {"usable": is_usable}
                json.dump(data, fp)
        elif args.command == "scan":
            print(">> start to scan code ...")
            self.__scan()
        else:
            print("[Error] need command(check, scan) ...")

    def __scan(self):
        """
        分析代码
        """
        # 代码目录直接从环境变量获取
        # source_dir = os.environ.get("SOURCE_DIR", None)
        # print("[debug] source_dir: %s" % source_dir)
        result_dir = os.getenv("RESULT_DIR", os.getcwd())
        if not os.path.exists(result_dir):
            os.makedirs(result_dir)

        self.compile(self.params)
        issues = self.analyze(self.params)
        # print("[debug] issues: %s" % issues)
        # 输出结果json文件到RESULT_DIR指定的目录下
        result_path = os.path.join(result_dir, "result.json")
        with open(result_path, "w") as fp:
            json.dump(issues, fp, indent=2)

    def compile(self, params):
        """
        编译执行函数
        :param params: 编译所需要的资源 1.项目地址 2. 编译命令 3. 环境变量参数 4.编译结果生成地址
        :return:
        """
        source_dir = os.environ.get("SOURCE_DIR", None)
        work_dir = os.path.join(params["task_dir"], "workdir")
        rules = params["rules"]
        rule_list = params["rule_list"]
        pre_cmd = params.get("pre_cmd", None)
        build_cmd = shlex.split(params.get("build_cmd", None))
        incr_scan = params.get("incr_scan", True)
        envs = os.environ

        # get compild cwd from env var
        build_cwd = os.environ.get("BUILD_CWD", None)
        compile_cwd = os.path.join(source_dir, build_cwd) if build_cwd else source_dir

        infer_result_dir = os.path.join(work_dir, "infer_result")
        # error_output = os.path.join(infer_result_dir, "report.json")

        # update_task_progress(request, 'infer工具开始监控编译', 30)
        # pre-process step
        # 可能会需要要前置命令做为clean project, 可以做全量，需要clean一下项目
        # 或者infer compile -- cmake .
        # infer compile -- ./configure
        if pre_cmd:
            self.__run_cmd(shlex.split(pre_cmd), cwd=compile_cwd)

        # cmake需要使用infer compile，同时也需要额外的编译命令
        # scan_cmd = ["infer", "run", "--keep-going", "--eradicate", "--jobs", "8"]

        # capture
        scan_capture_cmd = ["infer", "capture", "--debug", "--continue", "--jobs", "8"]
        # 增量--reactive
        if incr_scan:
            scan_capture_cmd.append("--reactive")
        # 针对iOS项目，如果默认与xcpretty结合使用，但是无法扫出问题，可以尝试无需使用xcpretty，这样会以infer自带的clang来编译项目
        if envs.get("INFER_NO_XCPRETTY", False):
            scan_capture_cmd.append("--no-xcpretty")
        # 编译捕获依赖，无须源码，jar包中class文件也能做到分析转换成中间文件。--dependencies
        if envs.get("INFER_DEPENDENCES", False):
            scan_capture_cmd.append("--dependencies")
        # 指定java的bootclasspath
        if envs.get("INFER_BOOTCLASSPATH", False):
            scan_capture_cmd.append("--bootclasspath")
            scan_capture_cmd.append(envs.get("INFER_BOOTCLASSPATH"))
        # 指定buck-out的根目录
        if envs.get("INFER_BUCK_OUT", False):
            scan_capture_cmd.append("--buck-out")
            scan_capture_cmd.append(envs.get("INFER_BUCK_OUT"))
        # 编译时候指定c++头文件model，可能会导致编译失败
        if envs.get("INFER_CXX_HEADER", False):
            scan_capture_cmd.append("--cxx-infer-headers")
            scan_capture_cmd.append(envs.get("INFER_CXX_HEADER"))

        # 设置特殊的option，比如--siof-safe-methods string, --no-default-linters,  "--compute-analytics", "--headers" --header会分析头文件使耗时家长
        if "INFER_CAPTURE_PARAMS" in envs:
            scan_capture_cmd += shlex.split(envs["INFER_CAPTURE_PARAMS"])

        scan_capture_cmd.extend(["-o", infer_result_dir, "--"])
        scan_capture_cmd.extend(build_cmd)

        # 若使用gradle构建，可能会报错，可以尝试-x lint解决
        if envs.get("INFER_NO_LINTER", False):
            scan_capture_cmd.extend(["-x", "lint"])
        # 指定iOS SDK版本
        if "INFER_IPHONEOS_TARGET_SDK_VERSION" in envs:
            scan_capture_cmd.extend(["--iphoneos-target-sdk-version", envs.get("INFER_IPHONEOS_TARGET_SDK_VERSION")])
        print("cmd: %s" % " ".join(scan_capture_cmd))
        _, _, returncode = self.__run_cmd(scan_capture_cmd, cwd=compile_cwd)
        print("编译结束，rc为：%d" % returncode)
        return True

    def analyze(self, params):
        """
        分析执行函数
        :param params: 分析所需要的资源 1.项目地址 2.工作地址 3.分析参数
        :return:
        """
        source_dir = os.environ.get("SOURCE_DIR", None)
        work_dir = os.path.join(params["task_dir"], "workdir")
        lang = params["lang"]
        envs = params.get("envs", {})
        rules = params.get("rules", None)
        infer_result_dir = os.path.join(work_dir, "infer_result")
        error_output = os.path.join(infer_result_dir, "report.json")
        build_cwd = os.environ.get("BUILD_CWD", None)
        compile_cwd = os.path.join(source_dir, build_cwd) if build_cwd else source_dir

        scan_analyze_cmd = [
            "infer",
            "analyze",
            "--debug",
            "--print-active-checkers",
            "--ml-buckets",
            "all",
            # "--no-default-checkers",
            "--incremental-analysis",
            "--keep-going",
            "-o",
            infer_result_dir,
        ]
        # 全量规则
        # 根据lang加载对应语言的checker
        if lang == "java":
            scan_analyze_cmd += [
                "--annotation-reachability",
                "--biabduction",
                "--bufferoverrun",
                "--datalog",
                "--lineage",
                "--loop-hoisting",
                "--pulse",
                "--scope-leakage",
                "--fragment-retains-view",
                "--printf-args",
                "--racerd",
                "--litho-required-props",
                "--cost",
                "--starvation",
            ]
        else:
            # oc、C/C++
            scan_analyze_cmd += [
                "--biabduction",
                "--bufferoverrun",
                "--datalog",
                "--lineage",
                "--liveness",
                "--loop-hoisting",
                "--pulse",
                "--racerd",
                "--siof",
                "--cost",
            ]
        # 设置特殊的option, 比如--no-default-checkers, --biabduction-only(在末尾生效,指定指开启biabduction-checker)
        if "INFER_ANALYZE_PARAMS" in envs:
            scan_analyze_cmd += shlex.split(envs["INFER_ANALYZE_PARAMS"])
        # run_cmd(scan_analyze_cmd, cwd=compile_cwd)
        print("cmd: %s" % " ".join(scan_analyze_cmd))
        _, _, returncode = self.__run_cmd(scan_analyze_cmd, cwd=compile_cwd)
        print("分析结束，rc为：%d" % returncode)

        # 结果处理
        # update_task_progress(request, '分析结果处理', 60)
        issues = []
        try:
            with open(error_output, "r") as f:
                raw_warning_json = json.load(f)
        except MemoryError as err:
            # 如果json结果文件过大，出现内存溢出，则使用ijson来解析json文件
            LogPrinter.info("一次性加载json文件内存溢出, 使用ijson流式读取解析的方式.")
            raw_warning_json = "json_file_too_large"

        if raw_warning_json != "json_file_too_large":  # 一次性加载json文件没有内存溢出的情况
            for issue in raw_warning_json:
                rule = issue.get("bug_type", None)
                if rule not in rules:
                    continue
                msg = issue.get("qualifier", None)
                line = int(issue.get("line"))
                path = issue.get("file", None)
                trace = issue.get("bug_trace", None)
                if len(trace):
                    refs = []
                    for ref in trace:
                        ref_line = ref["line_number"]
                        ref_msg = ref["description"]
                        # tags = ref['node_tags'] 新版本infer-0.14.0以后去除了该标签
                        ref_path = ref["filename"]
                        if not ref_msg:
                            continue
                        refs.append({"line": ref_line, "msg": ref_msg, "path": ref_path})
                    issues.append({"path": path, "rule": rule, "msg": msg, "line": line, "refs": refs})
                else:
                    issues.append({"path": path, "rule": rule, "msg": msg, "line": line})
        else:  # json结果过大无法一次性加载的情况，且json被压缩在一行，无法使用逐行处理的方式，相对耗时
            self._large_json_handle(error_output, rules, issues)

        return issues

    def _large_json_handle(self, error_output, rules, issues):
        """
        流式处理过大Json文件
        [
          {
            "bug_class": "PROVER",
            "kind": "ERROR",
            "bug_type": "NULL_DEREFERENCE",
            "qualifier": "pointer `s` last assigned on line 12 could be null and is dereferenced at line 13, column 3.",
            "severity": "HIGH",
            "visibility": "user",
            "line": 13,
            "column": 3,
            "procedure": "test",
            "procedure_id": "test.098f6bcd4621d373cade4e832627b4f6",
            "procedure_start_line": 11,
            "file": "hello.c",
            "bug_trace": [
              {
                "level": 0,
                "filename": "hello.c",
                "line_number": 11,
                "column_number": 1,
                "description": "start of procedure test()"
              },
              ...
            ],
            "key": "hello.c|test|NULL_DEREFERENCE",
            "node_key": "df5c83dfdfb79926d42976bfa5b88b70",
            "hash": "4facc3dcd927de905b07688d040f0139",
            "bug_type_hum": "Null Dereference",
            "censored_reason": ""
          },
          ...
        ]
        :return:
        """

        import ijson
        f = open(error_output, "r")
        parser = ijson.parse(f)
        is_in_issue = False
        is_in_trace = False
        refs = []
        for prefix, event, value in parser:
            # print(prefix, event, value)
            if is_in_issue:  # 在一个issue的范围内
                if prefix == "item.bug_type":
                    if value in rules:
                        rule = value
                    else:
                        is_in_issue = False
                        continue
                if prefix == "item.qualifier":
                    msg = value
                if prefix == "item.line":
                    line = value
                if prefix == "item.file":
                    path = value

                # bug_trace
                self._bug_trace_handle(is_in_trace, refs, prefix, event, value)

                if prefix == "item" and event == "end_map":
                    is_in_issue = False
                    issues.append({"path": path, "rule": rule, "msg": msg, "line": line, "refs": refs})
                    refs = []
            # 不在一个issue的范围内，需要寻找下一个issue的开始
            elif prefix == "item" and event == "start_map":
                is_in_issue = True
        f.close()

    def _bug_trace_handle(self, is_in_trace, refs, prefix, event, value):
        """
        处理bug trace
        :param is_in_trace:
        :param refs:
        :param prefix:
        :param event:
        :param value:
        :return:
        """
        if is_in_trace:
            if prefix == "item.bug_trace.item.line_number":
                ref_line = value
            if prefix == "item.bug_trace.item.description":
                ref_msg = value
                if not ref_msg:
                    is_in_trace = False
                    # continue
            if prefix == "item.bug_trace.item.filename":
                ref_path = value
            if prefix == "item.bug_trace.item" and event == "end_map":
                is_in_trace = False
                refs.append({"line": ref_line, "msg": ref_msg, "path": ref_path})
        elif prefix == "item.bug_trace.item" and event == "start_map":
            is_in_trace = True
