import { useEffect, useState } from 'react';
import { Image } from 'antd';
import { client, type InspectionPhoto } from '../api';
import { mediaPreviewSource } from '../mediaPreview';

export default function PhotoPreview({ photo, label, size = 64 }: { size?: number; photo: Pick<InspectionPhoto, 'media'>; label: string }) {
  const url = photo.media?.url;
  const [src, setSrc] = useState<string>();
  useEffect(() => {
    const source = mediaPreviewSource(url);
    setSrc(undefined);
    if (!source?.authenticated) { setSrc(source?.url); return; }
    let active = true;
    let objectUrl: string | undefined;
    client.get(source.url, { responseType: 'blob' }).then(({ data }) => {
      if (active) { objectUrl = URL.createObjectURL(data); setSrc(objectUrl); }
    }).catch(() => undefined);
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [url]);
  return src ? <Image src={src} alt={label} width={size} height={size} preview={{ mask: false }} />
    : <span className="inspection-photo-unavailable">暂无预览</span>;
}
