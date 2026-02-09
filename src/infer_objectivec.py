#!/usr/bin/env python
# -*- encoding: utf-8 -*-
# Copyright (c) 2025 THL A29 Limited
#
# This source code file is made available under Apache License
# See LICENSE for details
# ==============================================================================


from tool import Tool


if __name__ == "__main__":
    tool = Tool()
    tool.params["lang"] = "objectivec"
    tool.run()
