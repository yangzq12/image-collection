#!/bin/bash
# 把需要的分片缓存到 data/raw，可重复执行。tar 只取开头一段。
cd "$(dirname "$0")/../data/raw"; H=https://huggingface.co/datasets
get(){ [ -s "$1" ] || { curl -sSfL --retry 3 -A image-collector/1.0 ${3:+-r 0-$3} -o "$1.part" "$2" && mv "$1.part" "$1"; echo "$1 $? $(stat -c %s "$1" 2>/dev/null)"; }; }
C=$H/Jingyi77/CHASM-Covert_Advertisement_on_RedNote/resolve/main
P=$H/creative-graphic-design/PittImageVideoAdsDataset/resolve/main/image_ads
X=$H/data-archetype/pexels_hq_diverse_2048/resolve/main/buckets
# 分片按标记排序，软广都在每组最后一包
for p in val/00004 train/00028 test/00007; do get ads-${p/\//-}.tar $C/$p.tar & done
for n in 3 47 90; do get pitt-$n.parquet $P/train-$(printf %05d $n)-of-00131.parquet & done
get pexels-p1024x1024.tar $X/p1024x1024/shard-000001.tar 28000000 &
# 分片编号不连续，按 data/shards.txt 里的真实文件名取
while read -r b f; do get pexels-$b.tar ${X%/buckets}/$f 28000000 & done < ../shards.txt
wait
