import os
import shutil
import sqlite3
from datetime import datetime

# パス定義
IIB_DB_PATH = r"C:\Users\seamo\StabilityMatrix\Data\Packages\stable-diffusion-webui-forge\extensions\sd-webui-infinite-image-browsing\iib.db"
GRID_DIRS = [
    r"C:\Users\seamo\StabilityMatrix\Data\Images\Text2ImgGrids",
    r"C:\Users\seamo\StabilityMatrix\Data\Images\Img2ImgGrids",
    r"C:\Users\seamo\StabilityMatrix\Data\Images\Saved"
]
IMG_DIRS = [
    r"C:\Users\seamo\StabilityMatrix\Data\Packages\stable-diffusion-webui-forge\outputs\txt2img-images",
    r"C:\Users\seamo\StabilityMatrix\Data\Packages\stable-diffusion-webui-forge\outputs\img2img-images"
]
SAVE_DIR = r"C:\Users\seamo\StabilityMatrix\Data\Images\Saved"


# 保存ディレクトリがなければ作成
os.makedirs(SAVE_DIR, exist_ok=True)

def get_liked_or_tagged_grid_paths():
    conn = sqlite3.connect(IIB_DB_PATH)

    # 画像とタグの一覧
    with sqlite3.connect(IIB_DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute("""
                        SELECT
                            image.id,
                            image.path,
                            image.date,
                            tag_id,
                            type
                        FROM
                            image
                            LEFT JOIN
                                (
                                    SELECT
                                        image_id,
                                        tag_id,
                                        type
                                    FROM
                                        image_tag
                                        INNER JOIN
                                            tag
                                        ON  image_tag.tag_id = tag.id
                                        AND tag.type = 'custom'
                                )
                            ON  image_id = id
                        ORDER BY
                            image.date,
                            tag_id
        """)
        rows = cursor.fetchall()

    # Grid画像だけ抽出
    grid_entries = []
    current_grid = None
    for img_id, path, date_str, tag_id, tag_type in rows:
        if os.path.basename(path).startswith("grid-"):
            if current_grid is None or current_grid["image_id"] != img_id:
                if current_grid is not None:
                    # 次のグリッドについたら、現在のグリッドをリストに登録。
                    grid_entries.append(current_grid)

                # 次のグリッドのデータを現在のグリッドに設定。
                current_grid= {
                    "image_id": img_id,
                    "image_path": path,
                    "image_date": datetime.fromisoformat(date_str),
                    "before_grid_date": current_grid["image_date"] if current_grid else datetime.min,
                    "full_path": path.replace("/", os.sep),
                    "tag_id_list": [tag_id] if tag_id is not None else []
                }
            else:
                current_grid["tag_id_list"].append(tag_id)

    # 最後に現在のグリッドをリストに登録。
    grid_entries.append(current_grid)

    return grid_entries

def get_images_in_time_range(start, end, images):
    result = []
    for ftime, fpath in images:
        if start < ftime <= end:
            result.append((ftime, fpath))
    return sorted(result)

def get_images():
    result = []
    for base_dir in IMG_DIRS:
        for root, _, files in os.walk(base_dir):
            for fname in files:
                if not (fname.lower().endswith(".png") or fname.lower().endswith(".jpg")):
                    continue
                fpath = os.path.join(root, fname)
                ftime = datetime.fromtimestamp(os.path.getmtime(fpath))
                result.append((ftime, fpath))
    return sorted(result)

def copy_with_rename(src, dst_dir, new_name):   
    try:
        dst_path = os.path.join(dst_dir, new_name)
        shutil.copy2(src, dst_path)
        return dst_path
    except Exception as e:
        print(f"Failed to copy {src} → {dst_path}: {e}")
        return None

def main():
    grid_entries = get_liked_or_tagged_grid_paths()
    org_images = get_images()

    for entity in grid_entries:
        if entity["tag_id_list"] == []: continue

        # 保存用ファイル名作成
        date_folder = os.path.basename(os.path.dirname(entity["full_path"]))
        grid_fname = f"{date_folder}_{os.path.basename(entity['full_path'])}"
        copied_grid_path = copy_with_rename(entity["full_path"], SAVE_DIR, grid_fname)

        # 対象期間の元画像を収集
        images = get_images_in_time_range(entity["before_grid_date"], entity["image_date"], org_images)
        all_count=len(images)
        current_count=0

        for i, (_, img_path) in enumerate(images):
            current_count += 1
            print(f"\r{current_count} / {all_count}", end='', flush=True)
            new_name = f"{grid_fname}_{i:03}.png"
            copy_with_rename(img_path, SAVE_DIR, new_name)

if __name__ == "__main__":
    main()
