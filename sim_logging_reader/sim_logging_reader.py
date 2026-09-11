# -*- coding: utf-8 -*-
"""
Read 3Di simulation logging and combine it with gridadmin geometry for easier analysis.
output geopackage is in output path: {result_path}/sim_logging_gpkg/{result_folder.name}_sim_logging.gpkg

For each result folder, the script writes one GeoPackage with these layers:
                - matrix.log
                - iteration.log
                - timestep_reduction.log
                - matrix_crash (nodes where the model crashed on a near-zero matrix diagonal element)

Each count layer contains all calculation nodes with a cumulative mention count:
                - count starts at 0, so nodes that are not in log files will have count=0
                - count is amount of times a node is in the log file

The matrix_crash layer only contains the node(s), if any, where matrix.log reports a
"near zero" diagonal element that causes the model to crash completely. This is an
exception and does not always occur, so the layer can be empty.

Notes:
                - timestep_reduction.log is partially implemented for 1D links only.
                        2D link handling is intentionally left out for now.
                - Output is written per result folder, so the script can process a list of
                        folders in one run.
                - Styling is applied to the GeoPackage layers for QGIS, with a color ramp based on the count values, 0 excluded.
                - Styling states 'no node count' when there are no nodes with count > 0 in a layer.
                - matrix_crash nodes are styled with a red '!' symbol.

Author: RGW 09-2026
"""

from ast import Raise
from typing import Any
from pathlib import Path
import json
import re
import sys
from pathlib import Path

import geopandas as gpd
from shapely.geometry import Point

from threedigrid.admin.gridadmin import GridH5Admin
from input import RESULT_FOLDERS

UTILS_DIR = Path(__file__).resolve().parent / "utils"
if str(UTILS_DIR) not in sys.path:
        sys.path.append(str(UTILS_DIR))

from gpkg_qgis_styling import (
        apply_qgis_styles_to_gpkg,
        apply_volume_error_style_to_gpkg,
        apply_matrix_crash_style_to_gpkg,
)
from general_utils import extract_zips


#################################### CONFIG ####################################

#fmt: off
LOG_FILES = [
        "matrix.log",
        "iteration.log",
        "timestep_reduction.log",
]

VOLUME_ERROR_THRESHOLD_PCT = 0.05  # volume error > this value (%) triggers a red legend symbol
# fmt: on

################################ HELPER FUNCTION ###############################
def _flow_summary_get_value(flow_sum_path: Path, subset: str, variable: str, **kwargs) -> float:
    """Returns a value from given subset, from variable, from flow_summary.json"""
    with open(flow_sum_path, encoding="utf-8") as f:
        data = json.load(f)
        variable_dict = data[subset][variable]

    return variable_dict.get("value")

def _get_volume_error_wrt_rain(result_folder: Path) -> float:
    """
    Return the volume error percentage relative to the rain:
        - (!) Rain is expected to be 0D_inflow plus rain_2D in volume balance (!)
    """
    flow_sum_path = result_folder / "flow_summary.json"
    if not flow_sum_path.exists():
        try:
            extract_zips(directory=flow_sum_path.parent, prefix_filter="log_files_sim_")
        except Exception as e:
            raise FileNotFoundError(f"Missing flow_summary.json in {result_folder}") from e
    else:
        rain_m3 = _flow_summary_get_value(
               flow_sum_path, subset="volume_balance", variable="rain_2D"
        )
        inflow_0d_m3 = _flow_summary_get_value(
                flow_sum_path, subset="volume_balance", variable="0D_inflow"
        )
        vol_error_m3 = _flow_summary_get_value(
                flow_sum_path, subset="volume_balance", variable="maximum_volume_error"
        )

        return (
            (vol_error_m3 / (rain_m3 + inflow_0d_m3)) * 100
            if (rain_m3 + inflow_0d_m3) > 0
            else None
        )

def _find_gridadmin_file(result_folder: Path) -> Path:
        """Return the gridadmin file in a result folder"""
        candidates = list(result_folder.glob("gridadmin.h5")) + list(result_folder.glob("gridadmin.H5"))
        if not candidates:
                raise FileNotFoundError(f"No gridadmin file found in {result_folder}")
        return candidates[0]

def _load_calculation_nodes(grid_h5: Path) -> gpd.GeoDataFrame:
        """Load all calculation nodes from gridadmin and return as GeoDataFrame."""
        ga = GridH5Admin(str(grid_h5))
        nodes = ga.nodes

        # Explicit node coordinates from gridadmin:
        if hasattr(nodes, "coordinates"):
                coords = nodes.coordinates
                x = coords[0, :]
                y = coords[1, :]
        else:
                raise AttributeError("Could not read node coordinates from gridadmin")

        ids = nodes.id
        geometry = gpd.points_from_xy(x, y)

        valid_mask = ids > 0  # calcnodes with id <= 0 are non-existent and without geom (!)

        gdf = gpd.GeoDataFrame(
                {"calculation_node_id": ids[valid_mask], "count": 0},
                geometry=geometry[valid_mask],
                crs=getattr(ga, "crs", None),
        )
        return gdf


def _parse_matrix_log(log_path: Path) -> dict[int, int]:
        """
        Count mentions of the problematic node in matrix.log.

        Threedi matrix.log line pattern resembles:
                42   92002,    162.2025,      0.5000      5.0001, ...
        where the second integer is the calculation node id.
        """
        counts: dict[int, int] = {}
        pattern = re.compile(r"^\s*\d+\s+(\d+),")
        with log_path.open("r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                        match = pattern.search(line)
                        if match:
                                node_id = int(match.group(1))
                                counts[node_id] = counts.get(node_id, 0) + 1
        return counts


MATRIX_CRASH_PATTERN = re.compile(r"nod,aii\(nod\)\s+(\d+)\s+([\d.Ee+-]+)")


def _parse_matrix_log_crash(log_path: Path) -> list[tuple[int, float]]:
        """
        Extract node(s) where the model crashed completely on a near-zero matrix
        diagonal element in matrix.log. This is an exception and does not always occur.

        Line pattern resembles:
                Matrix diagonal element in 1D domain, near zero;nod,aii(nod)    3082  0.2351E-12
        where 3082 is the calculation node id and the trailing value is aii(nod).
        """
        crashes: list[tuple[int, float]] = []
        with log_path.open("r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                        if "aii(nod)" not in line:
                                continue
                        match = MATRIX_CRASH_PATTERN.search(line)
                        if match:
                                crashes.append((int(match.group(1)), float(match.group(2))))
        return crashes


def _parse_iteration_log(log_path: Path) -> dict[int, int]:
        """
        Count mentions of the node of max deviation in iteration.log.

        Data rows resemble:
                0    1860.0000          187    7  16     2454 9.752198E-05 1.000000E-05
        where the node id is the integer after the iteration counters.
        """
        counts: dict[int, int] = {}
        pattern = re.compile(r"^\s*\d+\s+\d+\.\d+\s+\d+\s+\d+\s+\d+\s+(\d+)\s+")
        with log_path.open("r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                        match = pattern.search(line)
                        if match:
                                node_id = int(match.group(1))
                                counts[node_id] = counts.get(node_id, 0) + 1
        return counts


def _parse_timestep_reduction_log(log_path: Path, grid_h5: Path) -> dict[int, int]:
        """
        Count mentions from timestep_reduction.log.

        For now only the 1D link is processed. Each mention increments the count of
        both calculation nodes connected to that 1D link.

        2D link handling is intentionally left out for now.
        """
        ga = GridH5Admin(str(grid_h5))
        lines = ga.lines

        # Build a lookup from calculation line id -> pair of node ids.
        # We use the line id from gridadmin, which matches the log's 1D link id in
        # the sample format.
        line_to_nodes: dict[int, tuple[int, int]] = {}
        if hasattr(lines, "line"):
                endpoints = lines.line
                for idx, line_id in enumerate(lines.id):
                        start_node = int(endpoints[0, idx])
                        end_node = int(endpoints[1, idx])
                        line_to_nodes[int(line_id)] = (start_node, end_node)

        counts: dict[int, int] = {}
        pattern = re.compile(
                r"^\s*(\d+),\s*([\d.]+),\s*([\d.]+)\s+([\d.]+),\s*([\d.]+),\s*(\d+),\s*(\d+)"
        )
        with log_path.open("r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                        match = pattern.search(line)
                        if not match:
                                continue
                        link_1d_id = int(match.group(6))
                        if link_1d_id == 0:
                                continue
                        nodes = line_to_nodes.get(link_1d_id)
                        if not nodes:
                                continue
                        for node_id in nodes:
                                counts[node_id] = counts.get(node_id, 0) + 1
        return counts


def _apply_counts(node_gdf: gpd.GeoDataFrame, counts: dict[int, int]) -> gpd.GeoDataFrame:
        """Return a copy of node_gdf with count values applied from counts dict."""
        out = node_gdf.copy()
        out["count"] = out["calculation_node_id"].map(lambda node_id: int(counts.get(int(node_id), 0)))
        return out


def process_result_folder(result_folder: Path, output_dir: Path) -> Path:
        """Process one result folder and write one GeoPackage with the requested layers."""
        grid_h5 = _find_gridadmin_file(result_folder)
        nodes = _load_calculation_nodes(grid_h5)

        log_paths = {name: result_folder / name for name in LOG_FILES}
        missing = [name for name, path in log_paths.items() if not path.exists()]
        if missing:
                raise FileNotFoundError(f"Missing log file(s) in {result_folder}: {', '.join(missing)}")

        matrix_counts = _parse_matrix_log(log_paths["matrix.log"])
        matrix_crashes = _parse_matrix_log_crash(log_paths["matrix.log"])
        iteration_counts = _parse_iteration_log(log_paths["iteration.log"])
        timestep_counts = _parse_timestep_reduction_log(log_paths["timestep_reduction.log"], grid_h5)

        output_dir.mkdir(parents=True, exist_ok=True)
        out_path = output_dir / f"{result_folder.name}_sim_logging.gpkg"

        vol_error_pct = _get_volume_error_wrt_rain(result_folder)
        status = "warning" if (vol_error_pct is not None and vol_error_pct > VOLUME_ERROR_THRESHOLD_PCT) else "ok"
        centroid = Point(nodes.geometry.x.mean(), nodes.geometry.y.mean())
        vol_error_gdf = gpd.GeoDataFrame(
                {"volume_error_pct": [round(vol_error_pct, 4) if vol_error_pct is not None else None], "status": [status]},
                geometry=[centroid],
                crs=nodes.crs,
        )

        log_layers = {
                "matrix.log": _apply_counts(nodes, matrix_counts),
                "iteration.log": _apply_counts(nodes, iteration_counts),
                "timestep_reduction.log": _apply_counts(nodes, timestep_counts),
        }

        aii_lookup = dict(matrix_crashes)
        crash_gdf = nodes[nodes["calculation_node_id"].isin(aii_lookup.keys())].drop(columns=["count"]).copy()
        crash_gdf["aii_value"] = crash_gdf["calculation_node_id"].map(lambda node_id: aii_lookup.get(int(node_id)))

        for layer_name, gdf in log_layers.items():
                gdf.to_file(out_path, layer=layer_name, driver="GPKG")
        crash_gdf.to_file(out_path, layer="matrix_crash", driver="GPKG")
        vol_error_gdf.to_file(out_path, layer="volume_error", driver="GPKG")

        apply_qgis_styles_to_gpkg(out_path, list(log_layers.keys()))
        apply_matrix_crash_style_to_gpkg(out_path, "matrix_crash")
        apply_volume_error_style_to_gpkg(out_path, "volume_error", VOLUME_ERROR_THRESHOLD_PCT, status)

        return out_path


def main() -> None:
        """Process all configured result folders."""
        created = []

        for result_folder in RESULT_FOLDERS:
                output_dir = result_folder / "sim_logging_gpkg"
                output_dir.mkdir(parents=True, exist_ok=True)
                if not result_folder.exists():
                        print(f"Skipping missing result folder: {result_folder}")
                        continue
                print(f"Processing {result_folder} ...")
                out_path = process_result_folder(result_folder, output_dir)
                created.append(out_path)
                print(f"  wrote {out_path}")

        if not created:
                raise SystemExit("No GeoPackages were created.")

        print("Done :).")


if __name__ == "__main__":
        main()
