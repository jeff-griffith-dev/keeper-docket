using Keeper.Core.Models;

namespace Keeper.Core.Interfaces;

public interface ICommitmentExtractor
{
    Task<ExtractionResult> ExtractCommitmentsAsync(
        string transcript,
        string? meetingDate = null,
        CancellationToken ct = default);
}
