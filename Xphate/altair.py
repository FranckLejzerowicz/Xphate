# ----------------------------------------------------------------------------
# Copyright (c) 2020, Franck Lejzerowicz.
#
# Distributed under the terms of the MIT License.
#
# The full license is in the file LICENSE, distributed with this software.
# ----------------------------------------------------------------------------

import altair as alt
import numpy as np
import pandas as pd

PARAMS = {'knn': 'knn ("k")', 'decay': 'decay ("alpha")', 't': 't'}
KEYS = ['sample_name'] + list(PARAMS)

def split_tables(full_pds):
    """Turn the long table (one row per point AND variable) into:
      points: one row per sample and parameter set (+ cluster columns)
      meta:   one row per sample (metadata columns)
      variables: {'N': {field: label}, 'Q': {field: label}}
    """
    points = full_pds[KEYS + ['PHATE1', 'PHATE2']].drop_duplicates(KEYS)
    meta = pd.DataFrame({'sample_name': points.sample_name.unique()})
    variables = {'N': {}, 'Q': {}}
    if 'variable' not in full_pds.columns:
        return points, meta, variables

    long = full_pds.loc[full_pds.variable.notna() & (full_pds.variable != 'NA')]
    for i, (name, rows) in enumerate(long.groupby('variable', sort=False)):
        # safe field names: "." or "[" in a column name would break Vega
        field = 'v%s' % i
        numeric = 'dtype' in rows and (rows['dtype'] == 'numerical').all()
        is_cluster = str(name).startswith('cluster_k')
        # clusters change with the parameters, metadata does not
        on = KEYS if is_cluster else ['sample_name']
        values = rows[on + ['factor']].drop_duplicates(on).rename(
            columns={'factor': field})
        if numeric:
            values[field] = pd.to_numeric(values[field], errors='coerce')
        else:
            values[field] = values[field].astype(str)
        if is_cluster:
            points = points.merge(values, on=on, how='left')
        else:
            meta = meta.merge(values, on=on, how='left')
        variables['Q' if numeric else 'N'][field] = str(name)
    return points, meta, variables


def param_controls(points):
    """One control per parameter that takes several values in the data."""
    controls, fixed = {}, []
    for col, label in PARAMS.items():
        values = sorted(points[col].unique().tolist())
        if len(values) == 1:
            fixed.append('%s = %s' % (label, values[0]))
            continue
        steps = None if isinstance(values[0], str) else np.diff(values)
        if steps is not None and np.allclose(steps, steps[0]):
            bind = alt.binding_range(min=values[0], max=values[-1],
                                     step=steps[0].item(), name=label + ': ')
        else:
            bind = alt.binding_select(options=values, name=label + ': ')
        controls[col] = alt.param(name='p_' + col, value=values[0], bind=bind)
    return controls, fixed


def make_panel(base, meta, variables, dtype, controls):
    fields = list(variables)
    select = alt.param(
        name='var_' + dtype,
        value=fields[0],
        bind=alt.binding_select(
            options=fields,
            labels=[variables[x] for x in fields],
            name='%s variable: ' % (
                'Categorical' if dtype == 'N' else 'Numerical')))

    chart = base
    from_meta = [x for x in fields if x in meta.columns]
    if from_meta:
        chart = chart.transform_lookup(
            lookup='sample_name',
            from_=alt.LookupData(meta, 'sample_name', from_meta))

    color = alt.Color('value:%s' % dtype, title=None)
    if dtype == 'Q':
        color = color.scale(scheme='viridis')

    return chart.transform_calculate(
        value='datum[%s]' % select.name
    ).transform_filter(
        'isValid(datum.value)'
    ).encode(
        color=color,
        tooltip=['sample_name:N', 'value:%s' % dtype,
                 'PHATE1:Q', 'PHATE2:Q'] + ['%s:N' % x for x in controls]
    ).add_params(
        select
    ).properties(
        title='%s variables' % (
            'Categorical' if dtype == 'N' else 'Numerical'),
        width=400, height=400
    ).add_params(
        alt.selection_interval(bind='scales', name='zoom_' + dtype)
    )


def selectors_figure(text, o_html, full_pds):
    points, meta, variables = split_tables(full_pds)
    controls, fixed = param_controls(points)

    base = alt.Chart(points).mark_point(size=20).encode(
        x=alt.X('PHATE1:Q', scale=alt.Scale(zero=False)),
        y=alt.Y('PHATE2:Q', scale=alt.Scale(zero=False)))
    # filter first, so that only one parameter set reaches the next steps
    for col, param in controls.items():
        base = base.transform_filter('datum.%s == %s' % (col, param.name))

    panels = [make_panel(base, meta, variables[x], x, controls)
              for x in ('N', 'Q') if variables[x]]
    if not panels:
        panels = [base.encode(tooltip=['sample_name:N']).interactive()]

    # each panel has its own color scale and legend
    chart = alt.hconcat(*panels).resolve_scale(color='independent')
    # the parameter controls are declared ONCE, and drive all panels
    if controls:
        chart = chart.add_params(*controls.values())

    title = {'text': text, 'color': 'black'}
    if fixed:
        title.update({'subtitle': 'Fixed: ' + ', '.join(fixed),
                      'subtitleColor': 'grey'})
    chart = chart.properties(title=alt.TitleParams(**title))

    with alt.data_transformers.enable('default', max_rows=None):
        chart.save(o_html)
    print('-> Written:', o_html)


def make_figure(i_table, i_res, o_html, full_pds, ts, ts_step,
                decays, decays_step, knns, knns_step, clusters, separate):
    # the parameter values are now read from the data itself (this also
    # works with `--i-res`); ts/decays/knns are kept for compatibility
    if not clusters and 'variable' in full_pds.columns:
        full_pds = full_pds.loc[
            ~full_pds.variable.str.startswith('cluster_k', na=False)]

    text = 'PHATE for table "%s"' % i_table
    if i_res:
        text = 'PHATE for pre-computed table "%s"' % i_res

    if separate:
        for values, subset in full_pds.groupby(list(PARAMS)):
            suffix = '-'.join('%s%s' % x for x in zip(PARAMS, values))
            selectors_figure(
                text, o_html.replace('.html', '_%s.html' % suffix), subset)
    else:
        selectors_figure(text, o_html, full_pds)




# def make_subplot(circ, select, tooltip, dtype):
#     if dtype == 'N':
#         title = 'Categorical variables'
#     elif dtype == 'Q':
#         title = 'Numerical variables'
#     tooltip.extend(['variable', 'factor'])
#     circ_dtype = circ.encode(
#         color='factor:%s' % dtype,
#         tooltip=tooltip
#     ).add_selection(
#         select
#     ).transform_filter(
#         select
#     ).properties(
#         title=title
#     )
#     return circ_dtype
#
#
# def selectors_figure(text, o_html, full_pds, ts, ts_step,
#                      decays, decays_step, knns, knns_step):
#
#     subtext = ['Parameters:']
#     tooltip = ['sample_name', 'PHATE1', 'PHATE2']
#
#     circ = alt.Chart(full_pds).mark_point(size=20).encode(
#         x='PHATE1:Q',
#         y='PHATE2:Q'
#     )
#
#     if knns_step:
#         slider_knns = alt.binding_range(
#             min=min(knns),
#             max=max(knns),
#             step=knns_step,
#             name='knn'
#         )
#         selector_knns = alt.selection_single(
#             name="knn",
#             fields=['knn'],
#             bind=slider_knns,
#             init={'knn': min(knns)}
#         )
#         tooltip.append('knn')
#         circ = circ.add_selection(
#             selector_knns
#         ).transform_filter(
#             selector_knns
#         )
#         subtext.append('knn ("k") = %s\n' % ', '.join(map(str, knns)))
#
#     if decays_step:
#         slider_decays = alt.binding_range(
#             min=min(decays),
#             max=max(decays),
#             step=decays_step,
#             name='decay'
#         )
#         selector_decays = alt.selection_single(
#             name="decay",
#             fields=['decay'],
#             bind=slider_decays,
#             init={'decay': min(decays)}
#         )
#         tooltip.append('decay')
#         circ = circ.add_selection(
#             selector_decays
#         ).transform_filter(
#             selector_decays
#         )
#         subtext.append('decay ("alpha") = %s\n' % ', '.join(map(str, decays)))
#
#     if ts_step:
#         slider_ts = alt.binding_range(
#             min=min(ts), max=max(ts), step=ts_step, name='t:')
#         selector_ts = alt.selection_single(
#             name="t", fields=['t'], bind=slider_ts, init={'t': min(ts)})
#         tooltip.append('t')
#         circ = circ.add_selection(
#             selector_ts
#         ).transform_filter(
#             selector_ts
#         )
#         subtext.append('t = %s\n' % ', '.join(map(str, ts)))
#
#     has_cats = 0
#     has_nums = 0
#     if 'variable' in full_pds.columns:
#
#         dtypes_set = set(full_pds['dtype'])
#         if 'categorical' in dtypes_set:
#             cats = full_pds.loc[full_pds.dtype == 'categorical']
#             cats_init = sorted([
#                 x for x in cats['variable'] if str(x) != 'nan'],
#                 key=lambda x: -len(x))[0]
#             cats_dropdown = alt.binding_select(
#                 options=cats['variable'].unique(), name='variable:')
#             cats_select = alt.selection_single(
#                 fields=['variable'], bind=cats_dropdown,
#                 name="categorical variable", init={'variable': cats_init})
#             cats_plot = make_subplot(
#                 circ, cats_select, list(tooltip), 'N')
#             has_cats = 1
#
#         if 'numerical' in dtypes_set:
#             nums = full_pds.loc[full_pds.dtype == 'numerical']
#             cats_init = sorted([
#                 x for x in nums['variable'] if str(x) != 'nan'],
#                 key=lambda x: -len(x))[0]
#             nums_dropdown = alt.binding_select(
#                 options=nums['variable'].unique(), name='variable:')
#             nums_select = alt.selection_single(
#                 fields=['variable'], bind=nums_dropdown,
#                 name="numerical variable", init={'variable': cats_init})
#             nums_plot = make_subplot(
#                 circ, nums_select, list(tooltip), 'Q')
#             has_nums = 1
#
#     title = {
#         "text": text,
#         "color": "black",
#     }
#     if subtext != ['Parameters:']:
#         title.update({
#             "subtitle": (subtext + ["(based on altair)"]),
#             "subtitleColor": "grey"
#         })
#
#     if has_nums and has_cats:
#         circ = alt.hconcat(cats_plot, nums_plot)
#     elif has_nums:
#         circ = nums_plot
#     elif has_cats:
#         circ = cats_plot
#
#     circ.save(o_html)
#     print('-> Written:', o_html)
#
#
# def single_figure(text, o_html, full_pds):
#
#     subtext = ['Parameters:']
#     tooltip = ['sample_name', 'PHATE1', 'PHATE2']
#
#     circ = alt.Chart(full_pds).mark_point(size=20).encode(
#         x='PHATE1:Q',
#         y='PHATE2:Q'
#     )
#
#     has_cats = 0
#     has_nums = 0
#     if 'variable' in full_pds.columns:
#         dtypes_set = set(full_pds['dtype'])
#         if 'categorical' in dtypes_set:
#             cats = full_pds.loc[full_pds.dtype == 'categorical']
#             cats_init = sorted([
#                 x for x in cats['variable'] if str(x) != 'nan'],
#                 key=lambda x: -len(x))[0]
#             cats_dropdown = alt.binding_select(
#                 options=sorted(cats['variable'].unique()), name='variable:')
#             cats_select = alt.selection_single(
#                 fields=['variable'], bind=cats_dropdown,
#                 name="categorical variable", init={'variable': cats_init})
#             cats_plot = make_subplot(
#                 circ, cats_select, list(tooltip), 'N')
#             has_cats = 1
#
#         if 'numerical' in dtypes_set:
#             nums = full_pds.loc[full_pds.dtype == 'numerical']
#             cats_init = sorted([
#                 x for x in nums['variable'] if str(x) != 'nan'],
#                 key=lambda x: -len(x))[0]
#             nums_dropdown = alt.binding_select(
#                 options=sorted(nums['variable'].unique()), name='variable:')
#             nums_select = alt.selection_single(
#                 fields=['variable'], bind=nums_dropdown,
#                 name="numerical variable", init={'variable': cats_init})
#             nums_plot = make_subplot(
#                 circ, nums_select, list(tooltip), 'Q')
#             has_nums = 1
#
#     title = {
#         "text": text,
#         "color": "black",
#     }
#     if subtext != ['Parameters:']:
#         title.update({
#             "subtitle": (subtext + ["(based on altair)"]),
#             "subtitleColor": "grey"
#         })
#
#     if has_nums and has_cats:
#         circ = alt.hconcat(cats_plot, nums_plot)
#     elif has_nums:
#         circ = nums_plot
#     elif has_cats:
#         circ = cats_plot
#
#     circ.save(o_html)
#     print('-> Written:', o_html)
#
#
# def make_figure(i_table, i_res, o_html, full_pds, ts, ts_step,
#                 decays, decays_step, knns, knns_step, clusters, separate):
#     if not clusters:
#         full_pds = full_pds.loc[~full_pds.variable.str.contains('cluster_k')]
#
#     text = []
#     if i_table:
#         text.append('PHATE for table "%s"' % i_table)
#     elif i_res:
#         text.append('PHATE for pre-computed table "%s"' % i_res)
#
#     if separate:
#         iterator = []
#         if ts != [None]:
#             ts_ = range(min(ts), (max(ts) + 1), ts_step)
#             iterator.append([('t', x) for x in ts_])
#         if knns != [None]:
#             knns_ = range(min(knns), (max(knns) + 1), knns_step)
#             iterator.append([('knn', x) for x in knns_])
#         if decays != [None]:
#             decays_ = range(min(decays), (max(decays) + 1), decays_step)
#             iterator.append([('decay', x) for x in decays_])
#         for its in itr.product(*iterator):
#             suffix = '-'.join(['%s%s' % (x[0], x[1]) for x in its])
#             cur_o_html = o_html.replace('.html', '_%s.html' % suffix)
#             cur_full_pds = full_pds.copy()
#             for (k, v) in its:
#                 cur_full_pds = cur_full_pds.loc[full_pds[k] == v]
#             single_figure(text, cur_o_html, cur_full_pds)
#     else:
#         selectors_figure(text, o_html, full_pds, ts, ts_step, decays,
#                          decays_step, knns, knns_step)


