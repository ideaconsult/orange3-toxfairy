import sys
from os import environ
from platform import system as host_os

import pandas as pd
import numpy as np

if host_os() == 'Windows':
    try:
        environ['R_HOME'] = environ['CONDA_PREFIX'] + '\\lib\\R'
    except KeyError as e:
        print(f'Error: Environment variable CONDA_PREFIX is not set: {e}', file=sys.stderr)

from rpy2 import robjects
from rpy2.robjects import pandas2ri
import rpy2.robjects as ro
from rpy2.robjects.vectors import ListVector
from rpy2.robjects.packages import importr, isinstalled
from itertools import product
from scipy.stats import bootstrap
from scipy.stats import rankdata
import re
import warnings

from sklearn.utils import resample

warnings.filterwarnings('ignore')


def get_source_package(package_name):
    if isinstalled(package_name):
        source_package = importr(package_name)
        return source_package
    else:
        utils.install_packages(package_name)
        source_package = importr(package_name)
        return source_package


# Attaches toxpiR so the TxpSlice / TxpModel calls in the R snippets below
# resolve. Moved here from calculations/__init__.py, where it ran on import
# of every module in the package, R needed or not.
base = importr("base")
utils = importr("utils")
utils.chooseCRANmirror(ind=1)
biocmanager = get_source_package('BiocManager')
biocmanager.install('S4Vectors', update=False, ask=False)
car = get_source_package('car')
toxpiR = get_source_package('toxpiR')


class TOX5:
    def __init__(self, data, cell, manual_names=None, manual_slices=None):
        self.data = data
        self.cell = cell
        self.manual_names = manual_names
        self.manual_slices = manual_slices

        self.__transformed_data_r = []
        self.__transformed_data = pd.DataFrame()
        self.__tox5_scores = pd.DataFrame()
        self.__all_slice_names = []
        self.__ci_slices = {}
        self.__ci_scores = {}
        self.__ci_ranks = {}
        self.__results_ci_df = pd.DataFrame()

        self.slice_names = []
        self.slices = []

    @property
    def all_slice_names(self):
        self.__all_slice_names = list((self.data.loc[:, self.data.columns.str.startswith(tuple(self.cell))]).keys())
        return self.__all_slice_names

    @property
    def transformed_data_r(self):
        return self.__transformed_data_r

    @property
    def transformed_data(self):
        return self.__transformed_data

    @property
    def tox5_scores(self):
        return self.__tox5_scores

    @property
    def ci_slices(self):
        return self.__ci_slices

    @property
    def ci_scores(self):
        return self.__ci_scores

    @property
    def ci_ranks(self):
        return self.__ci_ranks

    @property
    def results_ci_df(self):
        return self.__results_ci_df

    def transform_data(self, user_transform_funcs):
        with ro.conversion.localconverter(ro.default_converter + pandas2ri.converter):
            r_from_pd_df = ro.conversion.get_conversion().py2rpy(self.data)

        slice_names_ = robjects.StrVector(self.all_slice_names)
        user_transform_funcs_r = robjects.ListVector(user_transform_funcs)

        transforming_data = robjects.r('''
            transforming_data <- function(slice_names_, df, tf_dict){
                    yeo_johnson_wrapper <- function(x) {
                        if (length(unique(x)) == 1){
                            return(x)
                        }else{
                      # Estimate the optimal lambda using powerTransform()
                        yeo_transform <- powerTransform(x, family = "yjPower")
                        lambda_est <- yeo_transform$yjlambda
                      # Apply the Yeo-Johnson transformation using the estimated lambda
                        transformed_data <- yjPower(x, yeo_transform$lambda, jacobian.adjusted = FALSE)
                        }
                    }
                    
                    tf1 <- TxpTransFunc(function(x) sqrt(x))
                    tf2 <- TxpTransFunc(function(x) -log10(x)+6)
                    tf3 <- TxpTransFunc(yeo_johnson_wrapper)
                    trans_func <- TxpTransFuncList(sqrt_x = tf1, log10x_6 = tf2, yeo_johnson = tf3)

                    test_slice <- list()
                    slice_names <- c()

                    for (x in slice_names_){
                        slice_names <- c(slice_names, x)

                        if (grepl("1st",x,ignore.case=TRUE)){
                            test_slice <- append(test_slice, x = TxpSlice(x, trans_func[rep(tf_dict[["1st"]], 1)]))
                        }else if (grepl("auc",x,ignore.case=TRUE)){
                            test_slice <- append(test_slice, x = TxpSlice(x, trans_func[rep(tf_dict[["auc"]], 1)]))
                        } else if (grepl("max",x,ignore.case=TRUE)){
                            test_slice <- append(test_slice, x = TxpSlice(x, trans_func[rep(tf_dict[["max"]], 1)]))
                        }
                    }

                    names(test_slice) <- rev(slice_names)
                    model <- TxpModel(txpSlices = test_slice)
                    results <- txpCalculateScores(model = model, input = df, id.var = 'material')

                    return (as.data.frame((sort(results)), id.name = "Material", score.name = "toxpi_score", rank.name = "rnk"))
            }
        ''')
        self.__transformed_data_r = transforming_data(slice_names_, r_from_pd_df, user_transform_funcs_r)

        with ro.conversion.localconverter(ro.default_converter + pandas2ri.converter):
            self.__transformed_data = ro.conversion.get_conversion().rpy2py(self.transformed_data_r)

    @staticmethod
    def _extract_endpoint(item):
        suffix_pattern = re.compile(r'(.+)(_w\d+)$')
        match = suffix_pattern.search(item)
        if match:
            # If a suffix is found, extract the part just before it
            item = match.group(1)
        return item.split('_')[-1]

    def generate_auto_slices(self, slicing_pattern='by_time_endpoint'):
        cell = set([item.split('_')[0] for item in self.all_slice_names])
        time = set([item.split('_')[1] for item in self.all_slice_names])
        endpoint = set([TOX5._extract_endpoint(item) for item in self.all_slice_names])
        self.slices = []

        if slicing_pattern == 'by_time_endpoint':
            self.slice_names = [f"{cell_str}_{time_str}_{endpoint_str}" for cell_str, time_str, endpoint_str in
                                product(cell, time, endpoint)]
            for cell_val, time_val, endpoint_val in product(cell, time, endpoint):
                tmp = []
                for string in self.all_slice_names:
                    pattern = fr'^(?=.*{cell_val})(?=.*{time_val})(?=.*{endpoint_val}).*'
                    if re.match(pattern, string):
                        tmp.append(string)
                if tmp:
                    self.slices.append(tmp)
        elif slicing_pattern == 'by_endpoint':
            self.slice_names = [f"{cell_str}_{endpoint_str}" for cell_str, endpoint_str in
                                product(cell, endpoint)]
            for cell_val, endpoint_val in product(cell, endpoint):
                tmp = []
                for string in self.all_slice_names:
                    pattern = fr'^(?=.*{cell_val})(?=.*{endpoint_val}).*'
                    if re.match(pattern, string):
                        tmp.append(string)
                if tmp:
                    self.slices.append(tmp)

    def add_weight(self, weight_factor, parameter):
        # parameter could be one of this: MAX, AUC, 1st_3SD, 1st_2SD
        cols_to_duplicate = [col for col in self.data.columns if parameter in col]

        for i in range(2, weight_factor + 1):
            for col in cols_to_duplicate:
                new_col_name = f'{col}_w{i}'
                self.data[new_col_name] = self.data[col]

    def calculate_tox5_scores(self, manual_slicing=False):
        if manual_slicing:
            slices_names = self.manual_names
            slices = self.manual_slices
        else:
            slices_names = self.slice_names
            slices = self.slices

        slices_names_r = robjects.StrVector(slices_names)
        slices_r = ListVector([(str(i), x) for i, x in enumerate(slices)])
        calculate_scores = robjects.r('''
                    calculate_scores <- function(df, slices_names_r, slices_r){
                        toxpi_slices <- list()
                        slice_names <- c()
                        i<-1
                        for (n in slices_names_r){
                            tmp <- unlist(slices_r[i])
                            i<-i+1
                            toxpi_slices <- append(toxpi_slices, TxpSlice(tmp))
                        }

                        names(toxpi_slices) <- slices_names_r
                        model <- TxpModel(txpSlices = as.TxpSliceList(toxpi_slices))
                        results <- txpCalculateScores(model = model, input = df, id.var = 'Material')
                        return (as.data.frame((sort(results)), id.name = "Material", score.name = "toxpi_score", rank.name = "rnk"))
                    }
                ''')

        result = calculate_scores(self.transformed_data_r, slices_names_r, slices_r)

        with ro.conversion.localconverter(ro.default_converter + pandas2ri.converter):
            self.__tox5_scores = ro.conversion.get_conversion().rpy2py(result)

    def calc_ci_slices(self, n_boot=1000, ci_level=0.95):
        unique_materials = self.transformed_data['Material'].unique()
        for material in unique_materials:
            material_data = self.transformed_data[self.transformed_data['Material'] == material]

            self.__ci_slices[material] = {}

            for group_name, group_columns in zip(self.slice_names, self.slices):
                group_data = material_data[group_columns]
                results = bootstrap(group_data.values, statistic=np.mean, n_resamples=n_boot, confidence_level=ci_level,
                                    random_state=42, method="percentile")
                ci_low, ci_high = results.confidence_interval
                self.__ci_slices[material][group_name] = [ci_low, ci_high]

    def _generate_ci_df(self):
        data = {
            'Material': [],
            'rank_ci_low': [],
            'rank_ci_high': [],
            'score_ci_low': [],
            'score_ci_high': []
        }

        for key in set(self.__ci_ranks.keys()).union(set(self.__ci_scores.keys())):
            data['Material'].append(key)
            data['rank_ci_low'].append(self.__ci_ranks.get(key, [None, None])[0])
            data['rank_ci_high'].append(self.__ci_ranks.get(key, [None, None])[1])
            data['score_ci_low'].append(self.__ci_scores.get(key, [None, None])[0])
            data['score_ci_high'].append(self.__ci_scores.get(key, [None, None])[1])

        df = pd.DataFrame(data)
        filtered_tox5_scores = self.tox5_scores[['Material', 'toxpi_score', 'rnk']]
        self.__results_ci_df = pd.merge(filtered_tox5_scores, df, on='Material', how='right')
        self.__results_ci_df = self.__results_ci_df.sort_values(by='rnk', ascending=True).reset_index(drop=True)

    def calc_ci(self, n_boot=1000, ci_level=0.95):
        self.__ci_scores = {}

        unique_materials = self.tox5_scores['Material'].unique()
        rank_scores = {}
        for material in unique_materials:
            material_data = self.tox5_scores[self.tox5_scores['Material'] == material]

            self.__ci_scores[material] = {}
            tmp_data = material_data.iloc[:, 3:].values

            results = bootstrap(tmp_data, statistic=np.mean, n_resamples=n_boot, confidence_level=ci_level,
                                random_state=42, method="percentile")
            ci_low, ci_high = results.confidence_interval
            distr = results.bootstrap_distribution
            rank_scores[material] = distr

            self.__ci_scores[material] = [ci_low, ci_high]

        rankings_dict = {material: [] for material in rank_scores.keys()}
        n_boot = len(next(iter(rank_scores.values())))
        for i in range(n_boot):
            sample_values = {material: rank_scores[material][i] for material in rank_scores.keys()}
            sample_df = pd.DataFrame.from_dict(sample_values, orient='index', columns=['value'])
            sample_df['Material'] = sample_df.index
            sample_df['rank'] = sample_df['value'].rank(method='average', ascending=False)
            for material in sample_df['Material']:
                rankings_dict[material].append(sample_df.loc[material, 'rank'])

        rankings_df = pd.DataFrame(rankings_dict)

        ci_lower = (1 - ci_level) / 2
        ci_upper = 1 - ci_lower
        self.__ci_ranks = {}

        for material in rankings_df.columns:
            lower_bound = np.percentile(rankings_df[material], ci_lower * 100)
            upper_bound = np.percentile(rankings_df[material], ci_upper * 100)
            self.__ci_ranks[material] = [lower_bound, upper_bound]

        self._generate_ci_df()

