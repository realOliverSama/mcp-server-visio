# -*- coding: utf-8 -*-
"""
Style API integration tests (T1-T8, spec: visio-style-api).
Starts server.py as a real stdio MCP server, drives a real Visio instance,
and asserts every new tool via read-back. No direct COM manipulation.
"""
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPO = Path(__file__).parent

passed = []


def check(name, cond, detail=""):
    assert cond, f"{name} FAILED: {detail}"
    passed.append(name)
    print(f"  PASS {name}")


async def call(session, tool, **args):
    r = await session.call_tool(tool, args)
    assert not r.isError, f"{tool} returned error: {r.content}"
    text = r.content[0].text
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"_text": text}


async def main():
    params = StdioServerParameters(
        command=str(REPO / ".venv" / "Scripts" / "python.exe"),
        args=[str(REPO / "server.py")],
        cwd=str(REPO),
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as s:
            await s.initialize()  # T8: stdout speaks clean MCP protocol

            tools = await s.list_tools()
            names = [t.name for t in tools.tools]
            new_tools = {"set_shape_style", "set_text_style", "set_connector_style",
                         "batch_style_shapes", "get_shape_style", "get_shape_cells",
                         "set_shape_cells", "set_page_style"}
            check("T0-tools-registered", new_tools <= set(names),
                  f"missing: {new_tools - set(names)}")
            check("T0-tool-count-29", len(names) == 29, f"got {len(names)}")

            await call(s, "create_diagram")

            sh1 = (await call(s, "add_shape", shape_type="rectangle",
                              x=2.0, y=2.0, text="样式测试"))["id"]
            sh2 = (await call(s, "add_shape", shape_type="rectangle",
                              x=6.0, y=2.0, text="Second"))["id"]

            # T1 (FR-001/FR-006): shape style + read-back
            await call(s, "set_shape_style", shape_id=sh1, fill_color="F7F8FA",
                       line_color="505050", line_weight=1.5, line_pattern=2,
                       rounding=0.08)
            st = await call(s, "get_shape_style", shape_id=sh1)
            check("T1-fill", st["fill"]["color"] == "F7F8FA", str(st["fill"]))
            check("T1-line-color", st["line"]["color"] == "505050", str(st["line"]))
            check("T1-line-weight", "1.5" in str(st["line"]["weight"]), str(st["line"]))
            check("T1-line-pattern", st["line"]["pattern"] == 2, str(st["line"]))
            check("T1-rounding", abs(st["rounding_in"] - 0.08) < 0.001, str(st["rounding_in"]))

            # T2 (FR-002): dual-channel fonts + size + bold + alignment
            await call(s, "set_text_style", shape_id=sh1, font_family="Arial",
                       asian_font_family="宋体", font_size=10.5, bold=True,
                       horizontal_align="center", vertical_align="middle")
            st = await call(s, "get_shape_style", shape_id=sh1)
            check("T2-latin-font", st["text"]["font"] == "Arial", str(st["text"]))
            check("T2-asian-font", st["text"]["asian_font"] in ("宋体", "SimSun"),
                  str(st["text"]["asian_font"]))
            check("T2-size", abs(st["text"]["size_pt"] - 10.5) < 0.05,
                  str(st["text"]["size_pt"]))
            check("T2-bold", st["text"]["bold"] is True, str(st["text"]))
            check("T2-halign", st["text"]["horizontal_align"] == "center", str(st["text"]))
            check("T2-valign", st["text"]["vertical_align"] == "middle", str(st["text"]))

            # T3 (FR-003): unresolvable font -> reported, other styles still applied
            r = await call(s, "set_text_style", shape_id=sh1,
                           font_family="NoSuchFont123", font_size=12)
            check("T3-unresolved", "NoSuchFont123" in r["unresolved_fonts"], str(r))
            st = await call(s, "get_shape_style", shape_id=sh1)
            check("T3-size-applied", abs(st["text"]["size_pt"] - 12) < 0.05,
                  str(st["text"]["size_pt"]))
            check("T3-font-kept", st["text"]["font"] == "Arial", str(st["text"]["font"]))

            # T4 (FR-004): connector style
            conn = (await call(s, "connect_shapes", from_shape_id=sh1,
                               to_shape_id=sh2, label="数据流"))["connector_id"]
            await call(s, "set_connector_style", connector_id=conn, line_pattern=2,
                       begin_arrow=4, end_arrow=4, arrow_size=2, label_bold=True)
            cells = await call(s, "get_shape_cells", shape_id=conn,
                               cells=["LinePattern", "BeginArrow", "EndArrow"])
            check("T4-dashed", cells["cells"]["LinePattern"]["result"].strip() == "2",
                  str(cells))
            check("T4-begin-arrow", cells["cells"]["BeginArrow"]["result"].strip() == "4",
                  str(cells))
            check("T4-end-arrow", cells["cells"]["EndArrow"]["result"].strip() == "4",
                  str(cells))

            # T5 (FR-005): batch with one invalid id
            r = await call(s, "batch_style_shapes", shape_ids=[sh1, sh2, 9999],
                           shape_style={"line_color": "9C3D3D"},
                           text_style={"font_size": 9})
            res = {e["shape_id"]: e for e in r["results"]}
            check("T5-valid-1", res[sh1]["ok"] is True, str(r))
            check("T5-valid-2", res[sh2]["ok"] is True, str(r))
            check("T5-invalid-reported", res[9999]["ok"] is False and "error" in res[9999],
                  str(r))
            st = await call(s, "get_shape_style", shape_id=sh1)
            check("T5-applied", st["line"]["color"] == "9C3D3D", str(st["line"]))

            # T6 (FR-007/FR-008): generic ShapeSheet escape hatch
            r = await call(s, "set_shape_cells", shape_id=sh1,
                           cells={"TxtWidth": "3 in", "Foo.Bar": "1"})
            check("T6-set-ok", r["cells"]["TxtWidth"].get("ok") is True, str(r))
            check("T6-unknown-cell", r["cells"]["Foo.Bar"]["error"] == "unknown cell",
                  str(r))
            r = await call(s, "get_shape_cells", shape_id=sh1, cells=["TxtWidth"])
            check("T6-read-back", r["cells"]["TxtWidth"]["result"].strip().startswith("3"),
                  str(r))

            # T7 (FR-009): page style
            r = await call(s, "set_page_style", width=8.27, height=11.69,
                           orientation="portrait")
            check("T7-portrait", r["orientation"] == "portrait" and r["width_in"] < r["height_in"],
                  str(r))
            r = await call(s, "set_page_style", width=11, height=8.5,
                           orientation="landscape")
            check("T7-landscape", r["orientation"] == "landscape"
                  and abs(r["width_in"] - 11) < 0.01, str(r))

            # 不调用 close_diagram：未保存的文档 Close() 会弹保存对话框阻塞 COM。
            # 测试文档由外部清理脚本统一关闭。

    print(f"STYLE API TESTS: PASS ({len(passed)}/{len(passed)})")


asyncio.run(main())
