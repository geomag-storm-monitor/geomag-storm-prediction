# Data

Document data provenance, formats, units, licenses, and acquisition methods here. `samples/` is intended only for small samples that may be stored in the repository.

Store raw datasets, Parquet archives, checkpoints, and generated models outside the repository or in ignored directories. The label source and target definition remain undecided.

## OMNI hourly sample

[`omni2_G5EkoCdAzt_sample.lst`](samples/omni2_G5EkoCdAzt_sample.lst) contains 100 hourly rows from 2012-01-01 00:00 through 2012-01-05 03:00 UTC. The accompanying [format file](samples/omni2_G5EkoCdAzT.fmt) lists the six columns in order. The first three identify the start of the hourly interval in UTC, followed by Bz in GSM (nT), solar wind speed (km/s), and the Kyoto Dst index (nT).

The source is Papitashvili and King (2020), [OMNI Hourly Data Set](https://doi.org/10.48322/1shr-ht18), NASA Goddard Space Flight Center Space Physics Data Facility. The data catalog lists CC0-1.0, and NASA requests [citation of the dataset and date of access](https://omniweb.gsfc.nasa.gov/html/citing.html). OMNI shifts solar wind timestamps toward their estimated arrival near Earth before computing the hourly averages. See the [OMNI 2 field and timing documentation](https://omniweb.gsfc.nasa.gov/html/ow_data.html).

## Reproduce the notebook experiment

In [OMNIWeb](https://omniweb.gsfc.nasa.gov/form/dx1.html), select **Create file**, **Hourly averaged**, `20120101` through `20171231`, and the Bz (GSM), flow speed, and Dst fields. Keep the full `.lst` and `.fmt` in an ignored directory such as `data/raw/`, or upload them to the Colab runtime. Set `stem` in the [notebook's first cell](../ml/notebooks/test_1.ipynb) to the path the runtime sees, without the file extension. Colab session uploads go under `/content/`. The 100-row sample covers the file format and one short replay. Training and evaluation require the full export.

The notebook trains a logistic regression model to predict `Dst <= -50 nT` in the hour following the input window. It trains on 2012–2014, selects the decision threshold on 2015, and evaluates on 2016–2017. The saved run used Spark 4.0.5, pandas 2.2.3, and scikit-learn 1.6.1.
