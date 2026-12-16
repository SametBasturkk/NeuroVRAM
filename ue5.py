"""Read-only Unreal filename inventory and IoStore header probe."""
import struct

MAGIC=b'-==--==--==--==-'

def probe_utoc(path):
    # Common FIoStoreTocHeader 144-byte layout. No payload or encrypted
    # directory index is accessed. Unknown versions/layouts fail closed.
    with path.open('rb') as f:head=f.read(144)
    if len(head)!=144 or head[:16]!=MAGIC:
        raise ValueError('not a recognized IoStore header')
    version=head[16]
    header_size,count,blocks,block_entry,methods,method_length,block_size,index_size,partitions=struct.unpack_from('<9I',head,20)
    if not 1<=version<=8 or header_size!=144:
        raise ValueError('unknown IoStore header version/layout')
    file_size=path.stat().st_size
    # Chunk IDs are 12 bytes; offset/length records 10 bytes.
    if count*22+header_size>file_size or index_size>file_size-header_size:
        raise ValueError('truncated or invalid IoStore table')
    flags=head[80]
    return {'toc_version':version,'chunk_count':count,'compression_blocks':blocks,
            'compression_block_size':block_size,'directory_index_bytes':index_size,
            'partition_count':partitions,'container_flags':flags,
            'encrypted':bool(flags&2),'signed':bool(flags&4),'indexed':bool(flags&8),
            'compressed':bool(flags&1)}

def inventory(root):
    for file in sorted(root.rglob('*')):
        if file.is_symlink() or not file.is_file():continue
        ext=file.suffix.lower()
        if ext not in {'.pak','.utoc','.ucas','.uasset','.ubulk','.uexp'}:continue
        paired=None
        if ext in {'.utoc','.ucas'}:
            paired=file.with_suffix('.ucas' if ext=='.utoc' else '.utoc').is_file()
        row={'file':str(file.relative_to(root)), 'type':'iostore' if ext in {'.utoc','.ucas'} else 'unreal-candidate',
             'bytes':file.stat().st_size,'paired':paired,'status':'inventory-only; cooked assets require engine-specific tools'}
        if ext=='.utoc':
            try:row.update(probe_utoc(file))
            except (ValueError,OSError) as exc:row['header_error']=str(exc)
        yield row
