import os
import shutil
import sqlite3
import json
from datetime import datetime
from db_handler import get_tagged_items_for_batch, get_all_physical_images
import config

IIB_DB_PATH = config.IIB_DB_PATH
SAVE_DIR = config.SAVE_DIR

def _path_to_url(path):
    base = config.BASE_DATA_DIR
    if path.startswith(base):
        rel = path[len(base):].replace("\\", "/")
        return "/Data" + rel
    return path

def get_liked_or_tagged_items():
    """db_handler の物理ファイルベースのスキャン結果を使ってアイテムを分類する。"""
    tagged_items = get_tagged_items_for_batch()
    
    grid_entries = []
    single_entries = []
    
    for item in tagged_items:
        is_grid = "grid-" in item["filename"].lower()
        
        item_type = "grid" if is_grid else "single"
        before_grid_date = datetime.min
        
        if item_type == "grid" and grid_entries:
            before_grid_date = grid_entries[-1]["image_date"]
            
        entry = {
            "image_id": item["image_id"],
            "image_date": datetime.fromisoformat(item["date"]),
            "full_path": item["full_path"],     # 実際に存在する物理パス
            "type": item_type,
            "tag_id_list": item["tag_ids"].split(",") if item["tag_ids"] else [],
            "before_grid_date": before_grid_date
        }
        
        if item_type == "grid":
            grid_entries.append(entry)
        else:
            single_entries.append(entry)
            
    return grid_entries, single_entries

def get_images_in_time_range(start, end, images):
    result = []
    for ftime, fpath in images:
        if start < ftime <= end:
            result.append((ftime, fpath))
    return sorted(result)

def get_images():
    """全物理ファイルをタイムスタンプ付きで取得（Gridのソース画像特定用）。"""
    physical, _ = get_all_physical_images()
    result = []
    for path in physical.values():
        try:
            ftime = datetime.fromtimestamp(os.path.getmtime(path))
            result.append((ftime, path))
        except Exception:
            pass
    return sorted(result)

def update_iib_path(image_id, new_abs_path):
    """IIBのデータベース内のパス情報を更新する。"""
    try:
        with sqlite3.connect(IIB_DB_PATH) as conn:
            cursor = conn.cursor()
            # IIBは絶対パスを使っているので、そのまま更新
            cursor.execute("UPDATE image SET path = ? WHERE id = ?", (new_abs_path, image_id))
            conn.commit()
            return True
    except Exception as e:
        print(f"Failed to update IIB path for image_id {image_id}: {e}")
        return False

def move_with_rename(src, dst_dir, new_name):
    """ファイルをコピーし、可能であれば元ファイルを削除する。ロック等で失敗してもプロセスが固まらないようにする。"""
    try:
        dst_path = os.path.join(dst_dir, new_name)
        # 1. 念のためファイルが存在するかチェック
        if not os.path.exists(src):
            print(f"Source not found (possibly moved already): {src}")
            return None
            
        # 2. コピー（上書き不可）
        if os.path.exists(dst_path):
            print(f"Destination already exists, skipping: {dst_path}")
            return dst_path
            
        shutil.copy2(src, dst_path)
        
        # 3. 削除（失敗しても無視して後続へ進む）
        try:
            os.remove(src)
        except Exception as e:
            print(f"Failed to remove source after copy (maybe locked): {src} -> {e}")
            
        return dst_path
    except Exception as e:
        print(f"Failed to move {src} → {dst_path}: {e}")
        return None

def get_preview():
    grids, singles = get_liked_or_tagged_items()
    grids_to_process = [g for g in grids if g["tag_id_list"]]
    
    items_to_process = grids_to_process + singles
    preview_data = []
    
    for item in items_to_process:
        preview_data.append({
            "image_id": item["image_id"],
            "filename": os.path.basename(item["full_path"]),
            "url": _path_to_url(item["full_path"]),
            "type": item["type"],
            "date": item["image_date"].strftime("%Y-%m-%d %H:%M")
        })
        
    preview_data.sort(key=lambda x: x["date"], reverse=True)
    return preview_data


def get_images():
    """全物理ファイルをタイムスタンプ付きで取得（Gridのソース画像特定用）。"""
    physical, _ = get_all_physical_images()
    result = []
    for path in physical.values():
        try:
            mtime = os.path.getmtime(path)
            result.append((mtime, path))
        except Exception:
            # getmtime may fail if file is moved concurrently
            pass
    return result

def run_batch_generator():
    yield 'data: ' + json.dumps({"phase": "init", "message": "Analyzing tagged items..."}) + '\n\n'
    grids, singles = get_liked_or_tagged_items()
    org_images = get_images()
    
    grids_to_process = [g for g in grids if g["tag_id_list"]]
    items_to_process = grids_to_process + singles
    total_items = len(items_to_process)
    
    yield 'data: ' + json.dumps({"phase": "moving_items", "message": f"Found {total_items} items to process.", "progress": f"0/{total_items}"}) + '\n\n'
    
    for g_idx, entity in enumerate(items_to_process):
        try:
            date_folder = os.path.basename(os.path.dirname(entity["full_path"]))
            target_fname = f"{date_folder}_{os.path.basename(entity['full_path'])}"
            
            item_type_label = "Set" if entity["type"] == "grid" else "Single"
            yield 'data: ' + json.dumps({"phase": "moving_items", "message": f"Moving {item_type_label} {g_idx+1}/{total_items}: {target_fname}", "progress": f"{g_idx+1}/{total_items}"}) + '\n\n'
            
            # 1. 物理移動
            new_dst = move_with_rename(entity["full_path"], SAVE_DIR, target_fname)
            
            # 2. DBパス更新（Grid or Single本体）
            if new_dst and entity.get("image_id"):
                update_iib_path(entity["image_id"], new_dst)
            
            if entity["type"] == "grid":
                images = get_images_in_time_range(entity["before_grid_date"], entity["image_date"], org_images)
                all_count = len(images)
                current_count = 0
                
                source_img_info = [] # (old_path, new_dst, img_id)
                
                # DB接続を一括で行うために情報を収集
                for i, (_, img_path) in enumerate(images):
                    current_count += 1
                    new_name = f"{target_fname}_{i:03}.png"
                    yield 'data: ' + json.dumps({"phase": "moving_sources", "message": f"Moving {target_fname} source {current_count}/{all_count}...", "progress": f"{current_count}/{all_count}"}) + '\n\n'
                    
                    # 物理移動
                    new_src_dst = move_with_rename(img_path, SAVE_DIR, new_name)
                    if new_src_dst:
                        source_img_info.append((img_path, new_src_dst))
                        
                if source_img_info:
                    try:
                        with sqlite3.connect(IIB_DB_PATH) as conn:
                            cursor = conn.cursor()
                            for old_path, new_path in source_img_info:
                                basename = os.path.basename(old_path)
                                # 旧パスまたはファイル名で見つける（より正確なマッチング）
                                cursor.execute("SELECT id, path FROM image WHERE path = ?", (old_path,))
                                row = cursor.fetchone()
                                if not row:
                                    # pathが完全一致しない場合（スラッシュ違いなど）のためにLIKEでも探す
                                    cursor.execute("SELECT id, path FROM image WHERE path LIKE ?", (f"%{basename}",))
                                    rows = cursor.fetchall()
                                    for r in rows:
                                        if os.path.normpath(r[1]) == os.path.normpath(old_path):
                                            row = r
                                            break
                                
                                if row:
                                    img_id = row[0]
                                    # 3. ソース画像のDBパス更新
                                    cursor.execute("UPDATE image SET path = ? WHERE id = ?", (new_path, img_id))
                                    
                                    # 4. タグの継承（Gridのタグをソース画像にも付与）
                                    if entity["tag_id_list"]:
                                        for tid in entity["tag_id_list"]:
                                            cursor.execute("SELECT 1 FROM image_tag WHERE image_id = ? AND tag_id = ?", (img_id, tid))
                                            if not cursor.fetchone():
                                                cursor.execute("INSERT INTO image_tag (image_id, tag_id) VALUES (?, ?)", (img_id, tid))
                            conn.commit()
                    except Exception as e:
                        print(f"Failed to update source images in DB: {e}")
        except Exception as e:
            yield 'data: ' + json.dumps({"phase": "error", "message": f"Unexpected error during {target_fname}: {e}"}) + '\n\n'
            print(f"Loop error: {e}")
            
    yield 'data: ' + json.dumps({"phase": "done", "message": "Batch process complete!"}) + '\n\n'

def delete_original_files():
    deleted_count = 0
    dirs_to_clean = [
        r"C:\Users\seamo\StabilityMatrix\Data\Packages\stable-diffusion-webui-forge\output\txt2img-images",
        r"C:\Users\seamo\StabilityMatrix\Data\Packages\stable-diffusion-webui-forge\output\img2img-images",
        r"C:\Users\seamo\StabilityMatrix\Data\Packages\stable-diffusion-webui-forge\output\txt2img-grids",
        r"C:\Users\seamo\StabilityMatrix\Data\Packages\stable-diffusion-webui-forge\output\img2img-grids",
        r"C:\Users\seamo\StabilityMatrix\Data\Images\Text2ImgGrids",
        r"C:\Users\seamo\StabilityMatrix\Data\Images\Img2ImgGrids",
        r"C:\Users\seamo\StabilityMatrix\Data\Images\text2img",
        r"C:\Users\seamo\StabilityMatrix\Data\Images\img2img"
    ]
    for dir_path in dirs_to_clean:
        if not os.path.exists(dir_path): continue
        
        # topdown=False を使うことで、一番深いフォルダ（中身）から処理して安全にディレクトリごと削除できる
        for root, dirs, files in os.walk(dir_path, topdown=False):
            # 1. まずそのフォルダ内の全ファイルを削除
            for fname in files:
                try:
                    os.remove(os.path.join(root, fname))
                    deleted_count += 1
                except Exception as e:
                    print(f"File delete failed: {e}")
                    
            # 2. 空になったフォルダ自体を削除（ただしベースとなる4つの大元フォルダは消さない）
            if root != dir_path:
                try:
                    os.rmdir(root)
                except Exception as e:
                    print(f"Dir delete failed: {e}")
                        
    return {"status": "success", "deleted_count": deleted_count}
