import Foundation

/// Table-driven CRC-32 with the zlib polynomial, updated incrementally.
///
/// The bundle trailer covers every preceding byte, so the writer updates this
/// as it streams to disk instead of holding a second copy of the data.
public struct CRC32 {
    /// The CRC of ``123456789`` (the standard known answer).
    public static let knownAnswer: UInt32 = 0xCBF4_3926

    private static let table: [UInt32] = (0..<256).map { index in
        var value = UInt32(index)
        for _ in 0..<8 {
            value = (value & 1) != 0 ? (value >> 1) ^ 0xEDB8_8320 : value >> 1
        }
        return value
    }

    private var state: UInt32

    public init() {
        state = 0xFFFF_FFFF
    }

    public mutating func update(_ data: Data) {
        data.withUnsafeBytes { raw in
            update(raw)
        }
    }

    public mutating func update(_ bytes: UnsafeRawBufferPointer) {
        var value = state
        for byte in bytes {
            value = (value >> 8) ^ CRC32.table[Int((value ^ UInt32(byte)) & 0xFF)]
        }
        state = value
    }

    /// Final value after all updates.
    public var checksum: UInt32 {
        state ^ 0xFFFF_FFFF
    }

    public static func checksum(of data: Data) -> UInt32 {
        var crc = CRC32()
        crc.update(data)
        return crc.checksum
    }
}
