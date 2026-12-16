// SHA-256 (FIPS 180-4), small and dependency-free, for checking firmware images.
#pragma once
#include <cstddef>
#include <cstdint>

namespace pa {

class Sha256 {
public:
    Sha256() { Reset(); }
    void Reset();
    void Update(const uint8_t* data, size_t len);
    void Final(uint8_t out[32]);
    static void Hash(const uint8_t* data, size_t len, uint8_t out[32])
    {
        Sha256 s;
        s.Update(data, len);
        s.Final(out);
    }

private:
    void Block(const uint8_t* p);
    uint32_t h_[8];
    uint8_t buf_[64];
    size_t n_ = 0;
    uint64_t bits_ = 0;
};

} // namespace pa
