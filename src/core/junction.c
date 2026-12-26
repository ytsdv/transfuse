#include <stdint.h>
#include <stddef.h>
#include <string.h>

#ifdef _WIN32
#include <windows.h>
#include <winioctl.h>
#include <wchar.h>

typedef struct {
    DWORD tag;
    WORD size, reserved;
    WORD offset, length, print_offset, print_length;
    WCHAR path[(MAXIMUM_REPARSE_DATA_BUFFER_SIZE-16)/2];
} MountPoint;

static int full(const char *text, size_t n, WCHAR *out) {
    WCHAR path[32768] = {0};
    if (!n || n >= 32768 || memchr(text, 0, n) ||
        !MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, text, (int)n, path, 32767)) return 0;
    DWORD size = GetFullPathNameW(path, 32768, out, NULL);
    return size > 0 && size < 32768;
}
#endif

// 1 creates, 2 verifies, 3 removes a verified junction. 0 checks for an ordinary directory.
int32_t tf_junction(int32_t op, const char *path, size_t n, const char *target, size_t m) {
#ifdef _WIN32
    WCHAR name[32768], dest[32768];
    if (!full(path, n, name)) return 0;
    if (!op) {
        DWORD flags = GetFileAttributesW(name);
        return flags != INVALID_FILE_ATTRIBUTES && (flags & FILE_ATTRIBUTE_DIRECTORY) &&
               !(flags & FILE_ATTRIBUTE_REPARSE_POINT);
    }
    if (!full(target, m, dest) || dest[1] != L':') return 0;
    size_t len = wcslen(dest);
    MountPoint data = {0};
    if (len*2+6 > sizeof(data.path)/sizeof(WCHAR)) return 0;
    if (op == 1 && !CreateDirectoryW(name, NULL)) return 0;
    DWORD access = op == 1 ? GENERIC_WRITE : (op == 3 ? DELETE : 0);
    HANDLE h = CreateFileW(name, access, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
        OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT, NULL);
    int ok = 0;
    DWORD count = 0;
    if (h != INVALID_HANDLE_VALUE) {
        if (op == 1) {
            data.tag = IO_REPARSE_TAG_MOUNT_POINT;
            data.length = (WORD)((4+len)*2);
            data.print_offset = data.length+2;
            data.print_length = (WORD)(len*2);
            data.size = 8+data.print_offset+data.print_length+2;
            memcpy(data.path, L"\\??\\", 8);
            memcpy(data.path+4, dest, len*2);
            memcpy(data.path+5+len, dest, len*2);
            ok = DeviceIoControl(h, FSCTL_SET_REPARSE_POINT, &data, 8+data.size, NULL, 0, &count, NULL);
        } else if (DeviceIoControl(h, FSCTL_GET_REPARSE_POINT, NULL, 0, &data, sizeof(data), &count, NULL)
                   && data.tag == IO_REPARSE_TAG_MOUNT_POINT && !data.offset &&
                   data.length == (len+4)*2 && count >= 16u+data.length &&
                   !memcmp(data.path, L"\\??\\", 8) && !memcmp(data.path+4, dest, len*2)) {
            FILE_DISPOSITION_INFO disposition = {TRUE};
            ok = op == 2 || SetFileInformationByHandle(h, FileDispositionInfo, &disposition, sizeof(disposition));
        }
        CloseHandle(h);
    }
    if (!ok && op == 1) RemoveDirectoryW(name);
    return ok;
#else
    (void)path; (void)n; (void)target; (void)m;
    return op == 0;
#endif
}
