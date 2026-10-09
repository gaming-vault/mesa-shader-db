#!/usr/bin/env python3
#
# Copyright 2020 Valve Corporation
#
# Based in part on report-fossil.py which is:
# Copyright © 2019 Intel Corporation

# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:

# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.

# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

import argparse
import csv
import pathlib
import typing
import os
import os.path
import sys
import importlib
import functools

import attr

if typing.TYPE_CHECKING:
    import typing_extensions

    class DiffProtocol(typing_extensions.Protocol):

        old: int
        new: int

    class ReportProtocol(typing_extensions.Protocol):

        _include_fn: typing.Callable[[Report, str, Result, Result], None | bool]
        statistics: typing.List[Statistic]
        num_shaders: int
        num_affected_shaders: int
else:
    class DiffProtocol:

        pass

    class ReportProtocol:

        pass

T = typing.TypeVar('T')

if os.isatty(sys.stdout.fileno()):
    set_red = '\033[31m'
    set_green = '\033[1;32m'
    set_yellow = '\033[1;33m'
    set_normal = '\033[0m'
else:
    set_red, set_green, set_yellow, set_normal = '', '', '', ''


def convert_csv_names(names: typing.List[str]) -> typing.FrozenSet[str]:
    return frozenset(names)

@attr.s(frozen=True, slots=True)
class Statistic(typing.Generic[T]):

    internal_name : str = attr.ib()
    csv_names : typing.FrozenSet[str] = attr.ib(converter=convert_csv_names)
    display_name : str = attr.ib()
    more_is_better : bool = attr.ib(False)
    is_hash : bool = attr.ib(False)
    is_float: bool = attr.ib(False)
    is_bool: bool = attr.ib(False)
    change_discard_others : bool = attr.ib(False)


statistics: typing.List[Statistic] = [
    # Generic statistics
    Statistic(internal_name='max_waves', csv_names=['Subgroups per SIMD', 'Max Waves Per Core'], display_name='MaxWaves', more_is_better=True),
    Statistic(internal_name='instrs', csv_names=['Instructions', 'Instruction Count'], display_name='Instrs'),
    Statistic(internal_name='code_size', csv_names=['Code size'], display_name='CodeSize'),

    # RADV statistics
    Statistic(internal_name='sgprs', csv_names=['SGPRs'], display_name='SGPRs'),
    Statistic(internal_name='vgprs', csv_names=['VGPRs'], display_name='VGPRs'),
    Statistic(internal_name='spilled_sgprs', csv_names=['Spilled SGPRs'], display_name='SpillSGPRs'),
    Statistic(internal_name='spilled_vgprs', csv_names=['Spilled VGPRs'], display_name='SpillVGPRs'),
    Statistic(internal_name='priv_vgprs', csv_names=['PrivMem VGPRs'], display_name='PrivVGPRs'),
    Statistic(internal_name='lds', csv_names=['LDS size'], display_name='LDS'),
    Statistic(internal_name='scratch', csv_names=['Scratch size'], display_name='Scratch'),
    # These ones are ACO-specific.
    Statistic(internal_name='latency', csv_names=['Latency'], display_name='Latency'),
    Statistic(internal_name='inv_throughput', csv_names=['Inverse Throughput'], display_name='InvThroughput'),
    Statistic(internal_name='vclause', csv_names=['VMEM Clause'], display_name='VClause'),
    Statistic(internal_name='sclause', csv_names=['SMEM Clause'], display_name='SClause'),
    Statistic(internal_name='hash', csv_names=['Hash'], display_name='Hash', is_hash=True),
    Statistic(internal_name='copies', csv_names=['Copies'], display_name='Copies'),
    Statistic(internal_name='branches', csv_names=['Branches'], display_name='Branches'),
    Statistic(internal_name='pre_sgprs', csv_names=['Pre-Sched SGPRs'], display_name='PreSGPRs'),
    Statistic(internal_name='pre_vgprs', csv_names=['Pre-Sched VGPRs'], display_name='PreVGPRs'),
    Statistic(internal_name='valu', csv_names=['VALU'], display_name='VALU'),
    Statistic(internal_name='salu', csv_names=['SALU'], display_name='SALU'),
    Statistic(internal_name='vmem', csv_names=['VMEM'], display_name='VMEM'),
    Statistic(internal_name='smem', csv_names=['SMEM'], display_name='SMEM'),
    Statistic(internal_name='vopd', csv_names=['VOPD'], display_name='VOPD', more_is_better=True),

    # Turnip statistics
    Statistic(internal_name='nops', csv_names=['NOPs Count'], display_name='NOPs'),
    Statistic(internal_name='movs', csv_names=['MOV Count'], display_name='MOVs'),
    Statistic(internal_name='covs', csv_names=['COV Count'], display_name='COVs'),
    Statistic(internal_name='full', csv_names=['Registers used'], display_name='Full'),
    Statistic(internal_name='half', csv_names=['Half-registers used'], display_name='Half'),
    Statistic(internal_name='ss', csv_names=['Instructions with SS sync bit'], display_name='(ss)'),
    Statistic(internal_name='sy', csv_names=['Instructions with SY sync bit'], display_name='(sy)'),
    Statistic(internal_name='ssstall', csv_names=['Estimated cycles stalled on SS'], display_name='(ss)-stall'),
    Statistic(internal_name='systall', csv_names=['Estimated cycles stalled on SY'], display_name='(sy)-stall'),
    Statistic(internal_name='stp', csv_names=['STP Count'], display_name='STPs'),
    Statistic(internal_name='ldp', csv_names=['LDP Count'], display_name='LDPs'),
    Statistic(internal_name='preamble_instrs', csv_names=['Preamble Instruction Count'], display_name='Preamble Instrs'),
    Statistic(internal_name='early_preamble', csv_names=['Early preamble'], display_name='Early Preamble', is_bool=True, more_is_better=True),

    # v3dv statistics
    Statistic(internal_name='thread_count', csv_names=['Thread Count'], display_name='Thread Count'),
    Statistic(internal_name='spill_size', csv_names=['Spill Size'], display_name='Spill Size'),
    Statistic(internal_name='tmu_spills', csv_names=['TMU Spills'], display_name='Spills'),
    Statistic(internal_name='tmu_fills', csv_names=['TMU Fills'], display_name='Fills'),
    Statistic(internal_name='read_stalls', csv_names=['Read Stalls'], display_name='Read Stalls'),

    # Anv statistics
    Statistic(internal_name='subgroup_size', csv_names=['Subgroup size'], display_name='Subgroup size', more_is_better=True, change_discard_others=True),
    Statistic(internal_name='send_count', csv_names=['SEND Count', 'SENDs'], display_name='Send messages'),
    Statistic(internal_name='loop_count', csv_names=['Loop Count', 'Loops'], display_name='Loop count'),
    Statistic(internal_name='cycle_count', csv_names=['Cycle Count', 'Cycles'], display_name='Cycle count'),
    Statistic(internal_name='spill_count', csv_names=['Spill Count', 'Spills'], display_name='Spill count'),
    Statistic(internal_name='fill_count', csv_names=['Fill Count', 'Fills'], display_name='Fill count'),
    Statistic(internal_name='scratch_size', csv_names=['Scratch Memory Size'], display_name='Scratch Memory Size'),
    Statistic(internal_name='max_live_registers', csv_names=['Max live registers'], display_name='Max live registers'),
    Statistic(internal_name='max_dispatch_width', csv_names=['Max dispatch width'], display_name='Max dispatch width', more_is_better=True),
    Statistic(internal_name='source_hash', csv_names=['Source hash'], display_name='Source Hash', is_hash=True),
    Statistic(internal_name='non_ssa_regs', csv_names=['Non SSA regs after NIR'], display_name='Non SSA regs after NIR'),
    Statistic(internal_name='grf_registers', csv_names=['GRF registers'], display_name='GRF registers'),
    Statistic(internal_name='vrt_size', csv_names=['VRT size'], display_name='VRT Size'),
    Statistic(internal_name='vrt_threads', csv_names=['VRT threads'], display_name='VRT Threads', more_is_better=True),

    # NAK statistics
    Statistic(internal_name='num_gpr', csv_names=['Number of GPRs'], display_name='Number of GPRs'),
    Statistic(internal_name='slm_size', csv_names=['SLM size'], display_name='SLM Size'),
    Statistic(internal_name='shared_size', csv_names=['Shared size'], display_name='Shared Size'),
    Statistic(internal_name='static_cycle_count', csv_names=['Static cycle count'], display_name='Static cycle count'),
    Statistic(internal_name='spills_to_mem', csv_names=['Spills to memory'], display_name='Spills to memory'),
    Statistic(internal_name='fills_from_mem', csv_names=['Fills from memory'], display_name='Fills from memory'),
    Statistic(internal_name='spills_to_reg', csv_names=['Spills to reg'], display_name='Spills to reg'),
    Statistic(internal_name='fills_from_reg', csv_names=['Fills from reg'], display_name='Fills from reg'),
    Statistic(internal_name='max_warps_per_sm', csv_names=['Max warps/SM'], display_name='Max warps/SM', more_is_better=True),

    # panvk statistics
    Statistic(internal_name='fma', csv_names=['FMA'], display_name='Estimated normalized FMA cycles', is_float=True),
    Statistic(internal_name='cvt', csv_names=['CVT'], display_name='Estimated normalized CVT cycles', is_float=True),
    Statistic(internal_name='sfu', csv_names=['SFU'], display_name='Estimated normalized SFU cycles', is_float=True),
    Statistic(internal_name='varying', csv_names=['Varying'], display_name='Estimated normalized Varying cycles', is_float=True),
    Statistic(internal_name='texture', csv_names=['Texture'], display_name='Estimated normalized Texture cycles', is_float=True),
    Statistic(internal_name='load_store', csv_names=['Load/store'], display_name='Estimated normalized Load/Store cycles', is_float=True),
    Statistic(internal_name='alu', csv_names=['ALU'], display_name='Estimated normalized ALU cycles', is_float=True),
    Statistic(internal_name='threads', csv_names=['Threads'], display_name='Maximum number of threads', more_is_better=True),
    Statistic(internal_name='loops', csv_names=['Loops'], display_name='Number of hardware loops'),
    Statistic(internal_name='spills', csv_names=['Spills'], display_name='Number of spill instructions'),
    Statistic(internal_name='fills', csv_names=['Fills'], display_name='Number of fill instructions'),
]

for n in range(8):
    statistics.append(Statistic(internal_name='cat{}'.format(n),
                                csv_names=['cat{} instructions'.format(n)],
                                display_name='Cat{}'.format(n)))


executables = {
    # common stage names
    'vertex' : 'vs',
    'tessellation control': 'tcs',
    'tessellation evaluation': 'tes',
    'geometry' : 'gs',
    'fragment': 'fs',
    'compute': 'cs',
    'task': 'task',
    'mesh': 'mesh',
    'raygen' : 'rgen',
    'any hit' : 'ahit',
    'closest hit' : 'chit',
    'miss' : 'miss',
    'intersection' : 'intersection',
    'callable' : 'callable',
    'kernel': 'ks',

    # RADV executable names
    'vertex + tessellation control' : 'vs_tcs',
    'tessellation evaluation + geometry' : 'tes_gs',
    'vertex + geometry' : 'vs_gs',
    'geometry copy' : 'gs_copy',

    # Turnip executable names
    'VS': 'vs',
    'Binning VS': 'binning_vs',
    'TCS': 'vs',
    'TES': 'tes',
    'GS': 'gs',
    'FS': 'fs',
    'CS': 'cs',

    # v3dv executable names
    'VS (Render)' : 'vs',
    'VS (Binning)' : 'binning_vs',
    'GS (Render)' : 'fs',
    'GS (Binning)' : 'binning_gs',
    'FS (Render)' : 'fs',
    'FS (Binning)' : 'binning_fs',
    'CS (Render)' : 'cs',

    # Anv executable names
    'SIMD8 fragment': 'fs.8',
    'SIMD16 fragment': 'fs.16',
    'SIMD32 fragment': 'fs.32',

    # panvk executable names
    'varying': 'varying',
    'vertex varying': 'vs_varying',
}


@attr.s(slots=True, these={stat.internal_name :
                           attr.ib(type=typing.Optional[int], default=None) for stat in statistics})
class Result:

    pass


@attr.s(slots=True)
class ResultFactory:

    stats: typing.List[Statistic] = attr.ib()
    func: typing.Callable[[typing.List[str]], Result] = attr.ib()

    @classmethod
    @functools.cache
    def from_column_names(cls, column_names: typing.Tuple[str],
                          inc_statistics: typing.Optional[typing.FrozenSet[Statistic]]):
        stats = []
        src = '''def get_result(row):
    result = Result()\n'''
        for i, name in enumerate(column_names):
            def filter_fn(stat):
                if inc_statistics and stat not in inc_statistics:
                    return False
                return name in stat.csv_names
            stat = next(filter(filter_fn, statistics), None)
            if not stat:
                continue

            stats.append(stat)
            src += f'    v = row[{i}]\n'
            if stat.is_hash:
                src += f'    if v: result.{stat.internal_name} = v\n'
            elif stat.is_float:
                src += f'    if v: result.{stat.internal_name} = float(v)\n'
            elif stat.is_bool:
                src += f'    if v:\n'
                src += f'        assert(v in (\'true\', \'false\'))\n'
                src += f'        result.{stat.internal_name} = 1 if v == \'true\' else 0\n'
            else:
                # Some drivers report integer statistics as floats (e.g. panvk)
                src += f'    if v:\n'
                src += f'        try: result.{stat.internal_name} = int(v)\n'
                src += f'        except ValueError: result.{stat.internal_name} = float(v)\n'
        src += '    return result\n'

        g: typing.Dict[str, typing.Any] = {'Result': Result}
        exec(src, g)
        return ResultFactory(stats, g['get_result'])

    def __call__(self, row: typing.List[str]) -> Result:
        return self.func(row)


def calculate_delta(diff: 'DiffProtocol', stat:Statistic, spec:str = '{}') -> str:
    color = set_normal
    if diff.new != diff.old:
        if (diff.new > diff.old) == stat.more_is_better:
            color = set_green
        else:
            color = set_red

    return color + spec.format(diff.new - diff.old) + set_normal

def calculate_percent(diff: 'DiffProtocol', stat:Statistic, spec:str = '{}') -> str:
    color = set_normal
    if diff.new != diff.old:
        if (diff.new > diff.old) == stat.more_is_better:
            color = set_green
        else:
            color = set_red

    res = ''
    if diff.new == diff.old:
        res = '.'
    elif diff.new and diff.old:
        res = '{:+.2%}'.format((diff.new / diff.old) - 1)
    elif not diff.old and not diff.new:
        res = '0.0%'
    elif not diff.old:
        res = '+inf%'
    elif not diff.new:
        res = '-inf%'
    return color + spec.format(res) + set_normal


def print_yellow(str):
    print(set_yellow + str + set_normal)


@attr.s(slots=True)
class ProgramDiff(DiffProtocol):

    name: str = attr.ib()
    old: int = attr.ib()
    new: int = attr.ib()


@attr.s(slots=True)
class Diff(DiffProtocol):

    stat: Statistic = attr.ib()
    old: int = attr.ib(0)
    new: int = attr.ib(0)
    old_affected: int = attr.ib(0)
    new_affected: int = attr.ib(0)
    helped: typing.Dict[str, ProgramDiff] = attr.ib(factory=dict)
    hurt: typing.Dict[str, ProgramDiff] = attr.ib(factory=dict)

    def get_only_affected(self):
        return Diff(stat = self.stat,
                    old = self.old_affected,
                    new = self.new_affected,
                    old_affected = self.old_affected,
                    new_affected = self.new_affected,
                    helped = self.helped,
                    hurt = self.hurt)

    def is_nonempty(self):
        return bool(self.helped) or bool(self.hurt)


def report_include_fn_factory(report):
    return report._gen_include(tuple(report.statistics))

report_attrs: typing.Dict[str, object] = {}
report_attrs['statistics'] = attr.ib()
report_attrs['_include_fn'] = attr.ib(default=attr.Factory(report_include_fn_factory, takes_self=True))
for stat in statistics:
    if stat.is_hash:
        continue
    # mypy can't infer the type of the lambda if I try to use one instead
    def factory(stat=stat):
        return Diff(stat)
    report_attrs[stat.internal_name] = attr.ib(factory=factory)
# https://github.com/python-attrs/attrs/issues/621
report_attrs['num_shaders'] = attr.ib(0, type=int)
report_attrs['num_affected_shaders'] = attr.ib(0, type=int)
@attr.s(slots=True, these=report_attrs)
class Report(ReportProtocol):

    def _discard_stats(self, name: str, stats: typing.List[typing.Tuple[Diff, int, int]]) -> None:
        for member, d0_m, d1_m in stats:
            member.old -= d0_m
            member.new -= d1_m
            if name in member.helped:
                del member.helped[name]
            if name in member.hurt:
                del member.hurt[name]

    @classmethod
    def _gen_include_internal(cls, stats: typing.List[Statistic]):
        src = '''def include(report, name, d0, d1):
    affected = False\n'''

        for i, stat in enumerate(stats):
            m = stat.internal_name
            src += f'''    d0_m = d0.{stat.internal_name}
    d1_m = d1.{stat.internal_name}
    if d0_m != None and d1_m != None:\n'''
            if stat.is_hash:
                src += '        affected = affected or d0_m != d1_m\n'
            else:
                src += f'''        member = report.{stat.internal_name}
        member.old += d0_m
        member.new += d1_m
        stat{i} = (d0_m, d1_m)
        if d0_m != d1_m:
            if d1_m {'>' if stat.more_is_better else '<'} d0_m:
                member.helped[name] = ProgramDiff(name, d0_m, d1_m)
            else:
                member.hurt[name] = ProgramDiff(name, d0_m, d1_m)
            affected = True
'''

        src += '''    if affected:
        report.num_affected_shaders += 1\n'''
        for i, stat in enumerate(stats):
            if stat.is_hash:
                continue
            src += f'''        report.{stat.internal_name}.old_affected += stat{i}[0]
        report.{stat.internal_name}.new_affected += stat{i}[1]
'''
        src += '    return affected\n'

        g: typing.Dict[str, typing.Any] = {'ProgramDiff': ProgramDiff}
        exec(src, g)
        return g['include']

    @classmethod
    @functools.cache
    def _gen_include(cls, stats: typing.Tuple[Statistic]):
        change_discard_others = [s for s in stats if s.change_discard_others]
        if len(change_discard_others) > 0:
            include_funcs = [cls._gen_include_internal([s]) for s in change_discard_others]
            rest = cls._gen_include_internal([s for s in stats if not s.change_discard_others])
            def include_fn(report, name, d0, d1):
                for fn in include_funcs:
                    if fn(report, name, d0, d1):
                        return
                rest(report, name, d0, d1)
            return include_fn
        else:
            return cls._gen_include_internal(list(stats))

    def include(self, name: str, d0: Result, d1: Result) -> None:
        self.num_shaders += 1
        self._include_fn(self, name, d0, d1)

    def get_diffs(self) -> typing.List[Diff]:
        return [getattr(self, stat.internal_name) for stat in statistics if hasattr(self, stat.internal_name)]

    def get_only_affected(self):
        diffs = {}
        for diff in self.get_diffs():
            diffs[diff.stat.internal_name] = diff.get_only_affected()
        return Report(statistics = self.statistics,
                      num_shaders = self.num_affected_shaders,
                      num_affected_shaders = self.num_affected_shaders,
                      **diffs)


def read_csv(csv_file: pathlib.Path, inc_statistics: typing.Optional[typing.FrozenSet[Statistic]],
             all_apps: typing.Set[str], stats: typing.Set[Statistic]) -> typing.Dict[typing.Tuple[str, str], Result]:
    data: typing.Dict[typing.Tuple[str, str], Result] = {}

    with csv_file.open('rt') as f:
        reader = csv.reader(f)
        stage_indices: typing.Dict[typing.Tuple[str, str], int] = {}
        for row in reader:
            if 'Database' in row:
                factory = ResultFactory.from_column_names(tuple(row), inc_statistics)
                stats.update(set(factory.stats))
                db_index = row.index('Database')
                hash_index = row.index('Pipeline hash')
                exec_index = row.index('Executable name')
                continue

            app = row[db_index]
            all_apps.add(app)
            name = '{}/{}'.format(row[hash_index], executables[row[exec_index]])
            stage_index = stage_indices.setdefault((app, name), 0)
            full_name = '{}/{}'.format(name, stage_index)
            data[(app, full_name)] = factory(row)
            stage_indices[(app, name)] += 1

    return data


def shorten_app_names(apps: typing.Set[str]) -> typing.Dict[str, str]:
    def would_cause_ambiguity(old_name: str, new_name: str, all_names, process):
        return any(process(other) == new_name for other in all_names if other != old_name)

    def simplify_app_names(mapping: typing.Dict[str, str], process):
        while True:
            new_app_names: typing.Dict[str, str] = {}
            for old, cur in mapping.items():
                new = process(cur)
                if new != cur and not would_cause_ambiguity(cur, new, mapping.values(), process):
                    new_app_names[old] = new
            mapping.update(new_app_names)
            if len(new_app_names) == 0:
                break

    # Remove hash and extension if it's not useful.
    app_mapping = {app : app for app in apps}
    def remove_hash_extension(name: str) -> str:
        head, tail = os.path.split(name)
        return os.path.join(head, tail.rsplit('.', 1)[0])
    simplify_app_names(app_mapping, remove_hash_extension)

    # Remove common base directory.
    if len(app_mapping) > 1:
        common_path = os.path.commonpath(list(app_mapping.values()))
        app_mapping = {old : new[len(common_path):].lstrip('/') for old, new in app_mapping.items()}
    elif len(app_mapping) == 1:
        app_mapping = {old : os.path.split(new)[1] for old, new in app_mapping.items()}

    return app_mapping


def compare_results(report: Report) -> None:
    for m in report.get_diffs():
        if m.old == m.new:
            continue

        split = ''
        if m.helped and m.hurt:
            split = '; split: '

            total_helped = ProgramDiff('', old=m.old, new=m.old)
            for helped in m.helped.values():
                total_helped.new += helped.new - helped.old
            split += '{}'.format(calculate_percent(total_helped, m.stat))

            total_hurt = ProgramDiff('', old=m.old, new=m.old)
            for hurt in m.hurt.values():
                total_hurt.new += hurt.new - hurt.old
            split += ', {}'.format(calculate_percent(total_hurt, m.stat))

        print('{}: {} -> {} ({}){}'.format(
            m.stat.display_name, m.old, m.new, calculate_percent(m, m.stat), split))
    print('')


def print_best_worst(results: typing.Dict[str, Result], name: str, worst: bool):
    stat = next(filter(lambda stat: name.lower() == stat.display_name.lower(), statistics), None)
    if not stat:
        return

    cond = lambda v: getattr(v[1], stat.internal_name) is not None
    key = lambda v: getattr(v[1], stat.internal_name)
    items = sorted(filter(cond, results.items()), key = key, reverse = stat.more_is_better != worst)[:40]

    name_col_size = max((len(item[0]) for item in items), default=0) + 5
    fmt = ' {{:{}}}{{}}'.format(name_col_size)

    for name, result in items:
        print(fmt.format(name, getattr(result, stat.internal_name)))
    print('')


def print_table_row(name: str, row_fmt: typing.List[str],
                    statistics: typing.Set[Statistic], report: Report):
    cols = [row_fmt[0].format(name), row_fmt[1].format(report.num_shaders)]
    i = 2
    for diff in report.get_diffs():
        if diff.stat in statistics:
            cols.append(calculate_percent(diff, diff.stat, row_fmt[i]))
            i += 1
    print(''.join(cols))

def print_tables(total: Report, apps: typing.Dict[str, Report]):
    stats_needed = set()
    for diff in total.get_diffs():
        if diff.old != diff.new:
            stats_needed.add(diff.stat)

    longest_app_name = max((len(name) for name in apps.keys()), default=0)
    app_cell_width = max(len('PERCENTAGE DELTAS'), longest_app_name) + 1

    cell_width = max((len(stat.display_name) for stat in stats_needed), default=0)
    cell_width = max(cell_width, len('+999.99%')) + 1

    stat_cols = [m.stat.display_name for m in total.get_diffs() if m.stat in stats_needed]
    row_fmt = [' {{:<{}}}'.format(app_cell_width), '{:<8}']
    row_fmt += ['{{:^{}}}'.format(max(len(col), 9) + 1) for col in stat_cols]
    legend_cols = ['PERCENTAGE DELTAS', 'Shaders'] + stat_cols
    legend = ''.join(fmt.format(col) for fmt, col in zip(row_fmt, legend_cols))

    i = 0
    num_spacing = max(1, len(apps.items()) // 20)
    spacing = (len(apps.items()) + num_spacing - 1) // num_spacing
    for name, app in sorted(apps.items(), key=lambda v: v[0]):
        if i % spacing == 0:
            print_yellow(legend)
        print_table_row(name, row_fmt, stats_needed, app);
        i += 1
    if len(apps) == 0:
        print_yellow(' ' + legend)
    print(' ' + '-' * len(legend))
    print_table_row('All affected', row_fmt, stats_needed, total.get_only_affected());
    print(' ' + '-' * len(legend))
    print_table_row('Total', row_fmt, stats_needed, total);
    print('')


def print_changes(title: str, report: Report, helped: bool, hurt: bool, name: str, sort):

    stat = next(filter(lambda stat: name.lower() == stat.display_name.lower(), statistics), None)
    if not stat:
        return

    diffs = getattr(report, stat.internal_name)
    changes: typing.List[ProgramDiff] = []
    if helped:
        changes += diffs.helped.values()
    if hurt:
        changes += diffs.hurt.values()
    changes = sorted(changes, key = lambda v: sort(v.new, v.old, v.name), reverse = True)[:40]

    name_col_size = max((len(diff.name) for diff in changes), default=0)
    name_col_size = max(name_col_size, len(title), 32) + 5

    print_yellow(' {{:{}}}Before     After      Delta      Percentage'.format(name_col_size).format(title))

    for diff in changes:
        print(' {{:{}}}{{:<11}}{{:<11}}{{}}{{}}'.format(name_col_size).format(diff.name, diff.old, diff.new,
              calculate_delta(diff, stat, '{:<+11}'), calculate_percent(diff, stat, '{:<11}')))
    print('')


def print_affected_shaders(names: typing.Set[str], before: typing.Dict[str, Result], after: typing.Dict[str, Result]):
    affected = []
    for name in names:
        before_res = before.get(name)
        after_res = after.get(name)
        assert before_res and after_res
        if attr.astuple(before_res, recurse=False) !=\
           attr.astuple(after_res, recurse=False):
            before_size = getattr(before_res, 'code_size', None) or 999999
            after_size = getattr(after_res, 'code_size', None) or 999999
            affected.append((name, max(before_size, after_size)))

    key = lambda v: v[1]
    count = 0
    for name, code_size in sorted(affected, key = key):
        print(' {}'.format(name))
        count += 1
        if count > 40:
            break
    print('')


def print_affected_apps(apps: typing.Dict[str, Report]):
    affected: typing.Set[str] = set()
    for name, app in apps.items():
        if app.num_affected_shaders:
            affected.add(name)

    for app_name in sorted(affected):
        print(' {}'.format(app_name))
    print('')


def report_ignored(names: typing.List[str], what: str, style: str):
    if not names:
        return

    print('*** {} are ignored:'.format(what), end='')

    if style == 'count' or style == 'full':
        print('', len(names))
        if style == 'count':
            print('')
            return

    if style == 'short':
        print('')
        msg = ', '.join(names[:5])
        if len(names) > 5:
            msg += ', and {} more'.format(len(names) - 5)
        print(msg)

        apps: typing.Set[str] = set()
        for name in names:
            apps.add(name.rsplit('/', 3)[0])
        app_list: typing.List[str] = sorted(apps)
        msg = 'from {} apps: {}'.format(len(app_list), ', '.join(app_list[:7]))
        if len(app_list) > 7:
            msg += '...'
        print(msg)
    else:
        for n in sorted(names):
            print(' ', n)

    print('')


def get_stat_list(names: typing.Optional[typing.List[str]], all_stats: typing.List[str]):
    if names == []:
        return all_stats
    return names or []


def main():
    drivers: typing.Set[str] = set()

    parser = argparse.ArgumentParser()
    parser.add_argument('csv', nargs='+', type=pathlib.Path, help='Path to CSV files')
    stat_list_arg = {'nargs':'*', 'default':None, 'type':str, 'metavar':'STAT',
                     'choices':[stat.display_name for stat in statistics if not stat.is_hash]}
    parser.add_argument('--apps', nargs='+', type=str, metavar='NAME', help='Only consider certain applications')
    parser.add_argument('--stats', **stat_list_arg, help='Only consider certain statistics')
    parser.add_argument('--rel-changes', **stat_list_arg, help='Show improvements sorted by relative change')
    parser.add_argument('--abs-changes', **stat_list_arg, help='Show improvements sorted by absolute change')
    parser.add_argument('--rel-small-changes', **stat_list_arg, help='Show improvements sorted by relative change divided by code size')
    parser.add_argument('--affected', action='store_const', const=True, help='Show affected shaders sorted by code size')
    parser.add_argument('--affected-apps', action='store_const', const=True, help='Show affected applications')
    parser.add_argument('--worst', **stat_list_arg, help='Show shaders which are worst')
    parser.add_argument('--best', **stat_list_arg, help='Show shaders which are best')
    parser.add_argument('--hide-table', action='store_const', const=True, help='Hide the table')
    parser.add_argument('--ignored-style', default='short', choices=['count', 'short', 'full'], help='How to report ignored shaders')
    args = parser.parse_args()

    for filename in args.csv:
        with open(filename, 'rt') as f:
            reader = csv.reader(f)
            for row in reader:
                if 'VGPRs' in row:
                    drivers.add('radv')
                elif 'SEND Count' in row:
                    drivers.add('anv')
                elif 'SENDs' in row:
                    drivers.add('anv')
                elif 'STP Count' in row:
                    drivers.add('turnip')
                elif 'TMU Fills' in row:
                    drivers.add('v3dv')
                elif 'SLM size' in row:
                    drivers.add('nvk')
                elif 'Varying' in row:
                    drivers.add('panvk')
                else:
                    continue

                break

    if len(drivers) == 0:
        print('Can\'t guess driver')
        sys.exit(1)
    if len(drivers) > 1:
        print('Results created from different drivers?')
        sys.exit(1)

    driver = next(iter(drivers))


    inc_statistics = None
    if args.stats:
        inc_statistics = frozenset(stat for stat in statistics if stat.display_name in args.stats)

    all_apps: typing.Set[str] = set()
    before_stats, after_stats = set(), set()
    before = read_csv(args.csv[0], inc_statistics, all_apps, before_stats)
    after = read_csv(args.csv[1], inc_statistics, all_apps, after_stats) if len(args.csv) >= 2 else None

    app_mapping = shorten_app_names(all_apps)
    app_filter = args.apps or app_mapping.values()
    before = {'{}/{}'.format(app_mapping[k[0]], k[1]) : v for k, v in before.items() if app_mapping[k[0]] in app_filter}
    if after:
        after = {'{}/{}'.format(app_mapping[k[0]], k[1]) : v for k, v in after.items() if app_mapping[k[0]] in app_filter}

    before_names = set(before.keys())

    names = set(before_names)
    if after:
        after_names = set(after.keys())

        # If a shader is only in one run or another don't include it,
        # otherwise we'll skew the overall results.
        names.intersection_update(after_names)

        only_in_after = list(after_names.difference(before_names))
        only_in_before = list(before_names.difference(after_names))
        report_ignored(only_in_after, 'Shaders only in \'after\' results', args.ignored_style)
        report_ignored(only_in_before, 'Shaders only in \'before\' results', args.ignored_style)

    if after is not None:
        stats_in_csv = list(before_stats | after_stats)
        apps = {app: Report(stats_in_csv) for app in app_filter}
        total = Report(stats_in_csv)
        for name in names:
            d0 = before.get(name)
            d1 = after.get(name)
            app = apps.get(name.rsplit('/', 3)[0])
            app.include(name, d0, d1)
            total.include(name, d0, d1)

        print('Totals:')
        compare_results(total)

        print('Totals from {} ({:.2%} of {}) affected shaders:'.format(
            total.num_affected_shaders,
            total.num_affected_shaders / max(1, total.num_shaders),
            total.num_shaders))
        compare_results(total.get_only_affected())

        affected_stats = [stat.display_name for stat in statistics if
                          hasattr(total, stat.internal_name) and
                          getattr(total, stat.internal_name).is_nonempty()]

        for name in get_stat_list(args.rel_changes, affected_stats):
            print_changes('RELATIVE IMPROVEMENTS - {}'.format(name),
                          total, True, False, name, lambda old, new, name: abs(new / max(old, 0.0001) - 1.0))

            print_changes('RELATIVE REGRESSIONS - {}'.format(name),
                          total, False, True, name, lambda old, new, name: abs(new / max(old, 0.0001) - 1.0))

        for name in get_stat_list(args.abs_changes, affected_stats):
            print_changes('ABSOLUTE IMPROVEMENTS - {}'.format(name),
                          total, True, False, name, lambda old, new, name: abs(new - old))

            print_changes('ABSOLUTE REGRESSIONS - {}'.format(name),
                          total, False, True, name, lambda old, new, name: abs(new - old))

        for name in get_stat_list(args.rel_small_changes, affected_stats):
            key = lambda old, new, name: abs(new / max(old, 0.0001) - 1.0) / max(before.get(name).code_size, after.get(name).code_size)

            print_changes('SMALL RELATIVE IMPROVEMENTS - {}'.format(name),
                          total, True, False, name, key)

            print_changes('SMALL RELATIVE REGRESSIONS - {}'.format(name),
                          total, False, True, name, key)

        if args.affected:
            print_yellow(' AFFECTED SHADERS')
            print_affected_shaders(names, before, after)

        if args.affected_apps:
            print_yellow(' AFFECTED APPLICATIONS')
            print_affected_apps(apps)

        if not args.hide_table:
            print_tables(total, apps)

    for name in get_stat_list(args.worst, [stat.display_name for stat in statistics]):
        print_yellow(' WORST SHADERS - {}'.format(name))
        print_best_worst(before, name, True)

    for name in get_stat_list(args.best, [stat.display_name for stat in statistics]):
        print_yellow(' BEST SHADERS - {}'.format(name))
        print_best_worst(before, name, False)


if __name__ == '__main__':
    main()

